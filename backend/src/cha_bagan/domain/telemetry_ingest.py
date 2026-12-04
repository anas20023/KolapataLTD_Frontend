from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class NormalizedSpan:
    trace_id: str
    span_id: str
    parent_span_id: str | None
    service: str
    kind: str
    status_code: int | str
    attributes: dict[str, Any]


@dataclass(frozen=True)
class IngestReport:
    spans: list[NormalizedSpan]
    logs: list[dict[str, Any]]
    duplicates_suppressed: int
    pipeline_faults: list[str] = field(default_factory=list)
    degraded_mode: bool = False


def normalize_semconv_attributes(attrs: dict[str, Any]) -> dict[str, Any]:
    """Translate old/new OTel HTTP semconv attributes while preserving originals."""
    out = dict(attrs)
    if "http.response.status_code" not in out and "http.status_code" in out:
        out["http.response.status_code"] = out["http.status_code"]
    if "url.path" not in out and "http.target" in out:
        out["url.path"] = out["http.target"]
    return out


def _extract_otlp_attrs(attr_list: list[dict[str, Any]]) -> dict[str, Any]:
    parsed: dict[str, Any] = {}
    for item in attr_list:
        key = item.get("key")
        val_obj = item.get("value", {})
        if not key or not isinstance(val_obj, dict):
            continue
        for vtype in ("stringValue", "intValue", "doubleValue", "boolValue"):
            if vtype in val_obj:
                parsed[key] = val_obj[vtype]
                break
    return normalize_semconv_attributes(parsed)


def ingest_otlp_payload(
    otlp: dict[str, Any],
    *,
    collector_up: bool = True,
    seen_span_keys: set[tuple[str, str]] | None = None,
) -> IngestReport:
    """Ingest OTLP resourceSpans/resourceLogs, dedupe replays, and detect collector pipeline faults."""
    seen = seen_span_keys if seen_span_keys is not None else set()
    spans: list[NormalizedSpan] = []
    logs: list[dict[str, Any]] = []
    dupes = 0
    faults: list[str] = []

    if not collector_up:
        faults.append("collector_outage_degraded")

    for rs in otlp.get("traces", {}).get("resourceSpans", []):
        res_attrs = _extract_otlp_attrs(rs.get("resource", {}).get("attributes", []))
        svc = str(res_attrs.get("service.name", "unknown"))
        for scope in rs.get("scopeSpans", []):
            for sp in scope.get("spans", []):
                tid = str(sp.get("traceId", ""))
                sid = str(sp.get("spanId", ""))
                key = (tid, sid)
                if key in seen:
                    dupes += 1
                    continue
                seen.add(key)
                attrs = _extract_otlp_attrs(sp.get("attributes", []))
                parent = sp.get("parentSpanId") or None
                kind = str(sp.get("kind", "INTERNAL"))
                if not tid or tid == "00000000000000000000000000000000":
                    faults.append(f"broken_traceparent:{sid}")
                status_val = attrs.get("http.response.status_code", sp.get("status", {}).get("code", 0))
                spans.append(
                    NormalizedSpan(
                        trace_id=tid,
                        span_id=sid,
                        parent_span_id=parent,
                        service=svc,
                        kind=kind,
                        status_code=status_val,
                        attributes=attrs,
                    )
                )

    for rl in otlp.get("logs", {}).get("resourceLogs", []):
        res_attrs = _extract_otlp_attrs(rl.get("resource", {}).get("attributes", []))
        svc = str(res_attrs.get("service.name", "unknown"))
        for scope in rl.get("scopeLogs", []):
            for rec in scope.get("logRecords", []):
                logs.append(
                    {
                        "service": svc,
                        "trace_id": rec.get("traceId"),
                        "body": rec.get("body", {}).get("stringValue", ""),
                        "attributes": _extract_otlp_attrs(rec.get("attributes", [])),
                    }
                )

    server_parents = {s.parent_span_id for s in spans if "SERVER" in s.kind.upper()}
    for sp in spans:
        if "CLIENT" in sp.kind.upper() and sp.span_id not in server_parents and int(sp.status_code or 0) >= 500:
            faults.append(f"orphan_client_span:{sp.span_id}")

    return IngestReport(
        spans=spans,
        logs=logs,
        duplicates_suppressed=dupes,
        pipeline_faults=faults,
        degraded_mode=not collector_up,
    )
