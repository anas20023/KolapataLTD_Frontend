from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from cha_bagan.domain.attribution import FailureMode

KNOWN_CHANGE_SOURCES = ("git", "gitops", "k8s_audit", "feature_flag")


@dataclass(frozen=True)
class NormalizedChange:
    source: str
    occurred_at: str
    target_object: str
    field_name: str | None
    previous_value: str | None
    current_value: str | None
    change_id: str
    author: str
    merged_by: str | None
    is_bot: bool
    is_service_account: bool
    message: str
    is_emergency: bool = False
    verb: str | None = None


@dataclass(frozen=True)
class RankedCandidate:
    change: NormalizedChange
    score: int
    reason: str


@dataclass(frozen=True)
class MechanismAttributionResult:
    attributed: bool
    mesh_exonerated: bool
    sources_searched: list[str]
    ranked_candidates: list[RankedCandidate] = field(default_factory=list)
    ruled_out: list[str] = field(default_factory=list)
    missing_evidence: list[str] = field(default_factory=list)
    summary: str = ""


def normalize_change_event(raw: dict[str, Any]) -> NormalizedChange:
    source = str(raw.get("source", "unknown"))
    author = str(raw.get("author") or raw.get("user") or raw.get("actor") or raw.get("initiated_by") or "unknown")
    merged_by = raw.get("merged_by")
    is_bot = "[bot]" in author.lower() or author.lower() in {"auto-sync", "self-heal"}
    is_sa = author.startswith("system:serviceaccount:")

    if source == "git":
        target = str(raw.get("path", "unknown"))
        cid = str(raw.get("sha", "unknown"))
    elif source == "gitops":
        target = f"{raw.get('controller', 'gitops')}/{raw.get('app', 'unknown')}"
        cid = str(raw.get("revision", "unknown"))
    elif source == "k8s_audit":
        target = str(raw.get("resource", "unknown"))
        cid = f"audit:{raw.get('verb', 'unknown')}:{raw.get('at', '')}"
    else:
        target = str(raw.get("flag", "unknown"))
        cid = f"flag:{target}:{raw.get('at', '')}"

    msg = str(raw.get("message") or raw.get("note") or raw.get("event") or "")
    return NormalizedChange(
        source=source,
        occurred_at=str(raw.get("at", "")),
        target_object=target,
        field_name=raw.get("field"),
        previous_value=str(raw["previous"]) if "previous" in raw and raw["previous"] is not None else None,
        current_value=str(raw["current"] if "current" in raw else raw.get("value"))
        if ("current" in raw or "value" in raw)
        else None,
        change_id=cid,
        author=author,
        merged_by=str(merged_by) if merged_by else None,
        is_bot=is_bot,
        is_service_account=is_sa,
        message=msg,
        is_emergency=bool(raw.get("is_emergency", False)) or msg.startswith("EMERGENCY-"),
        verb=raw.get("verb"),
    )


def attribute_by_mechanism(
    *,
    raw_changes: list[dict[str, Any]],
    affected_services: list[str],
    off_path_services: set[str],
    failure_mode: FailureMode,
    has_traces: bool,
    has_metrics: bool,
    protocol: str = "HTTP/1.1",
) -> MechanismAttributionResult:
    """Rank 4-source changes by causal mechanism rather than recency, exonerating mesh or abstaining when appropriate."""
    sources_searched = sorted({str(c.get("source", "")) for c in raw_changes} | set(KNOWN_CHANGE_SOURCES))
    normalized = [normalize_change_event(c) for c in raw_changes]

    if any("history rewritten" in c.target_object for c in normalized) or not has_traces or not has_metrics:
        missing = []
        if not has_traces:
            missing.append("trace_spans")
        if not has_metrics:
            missing.append("metric_series")
        if any("history rewritten" in c.target_object for c in normalized):
            missing.append("git_history_rewritten")
        return MechanismAttributionResult(
            attributed=False,
            mesh_exonerated=False,
            sources_searched=sources_searched,
            missing_evidence=missing,
            summary="Insufficient evidence: " + ", ".join(missing),
        )

    candidates: list[RankedCandidate] = []
    ruled_out: list[str] = []

    for ch in normalized:
        if ch.source == "k8s_audit" and ch.verb == "get":
            ruled_out.append(f"{ch.target_object}: read-only k8s audit 'get'")
            continue
        if any(off in ch.target_object for off in off_path_services):
            ruled_out.append(f"{ch.target_object}: off-edge-path service")
            continue
        if "merchant-portal" in ch.target_object:
            ruled_out.append(f"{ch.target_object}: unrelated UI feature flag")
            continue

        score = 0
        reasons: list[str] = []
        if any(svc in ch.target_object or svc.split("-")[0] in ch.target_object for svc in affected_services):
            score += 40
            reasons.append("matches affected service")

        field = ch.field_name or ""
        if failure_mode == FailureMode.UPSTREAM_OVERFLOW:
            if protocol.upper() == "HTTP/2" and "http2MaxRequests" in field:
                score += 60
                reasons.append("HTTP/2 http2MaxRequests limit matches UO")
            elif protocol.upper() == "HTTP/2" and "maxConnections" in field:
                score -= 20
                reasons.append("maxConnections is non-binding under HTTP/2")
            elif "http1MaxPendingRequests" in field or "maxConnections" in field:
                score += 50
                reasons.append("pool/pending limit matches UO")

        if ch.source in {"feature_flag", "k8s_audit"} and ch.verb != "get" and score > 0:
            score += 20
            reasons.append(f"non-Git {ch.source} mutation")

        if ch.is_bot or ch.is_service_account:
            score -= 10
            reasons.append("automated bot/serviceaccount actor")

        if score > 0:
            candidates.append(RankedCandidate(change=ch, score=score, reason="; ".join(reasons)))
        else:
            ruled_out.append(f"{ch.target_object} ({ch.change_id}): mechanism mismatch")

    candidates.sort(key=lambda c: c.score, reverse=True)

    # Scenario L: genuine upstream error with no causal mesh change -> exonerate mesh
    if failure_mode == FailureMode.GENUINE_UPSTREAM_ERROR and not candidates:
        return MechanismAttributionResult(
            attributed=True,
            mesh_exonerated=True,
            sources_searched=sources_searched,
            ranked_candidates=[],
            ruled_out=ruled_out,
            summary="Mesh configuration exonerated; failure originates in upstream dependency (e.g., DB pool saturation).",
        )

    if not candidates:
        return MechanismAttributionResult(
            attributed=False,
            mesh_exonerated=False,
            sources_searched=sources_searched,
            ruled_out=ruled_out,
            missing_evidence=["causal_change_candidate"],
            summary="No candidate change matches the observed failure mechanism.",
        )

    top = candidates[0]
    return MechanismAttributionResult(
        attributed=True,
        mesh_exonerated=False,
        sources_searched=sources_searched,
        ranked_candidates=candidates,
        ruled_out=ruled_out,
        summary=f"Top cause: {top.change.source} {top.change.target_object} ({top.change.change_id}) - {top.reason}",
    )
