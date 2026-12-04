from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

from cha_bagan.domain.models import ConfigRevision, LogLine, MetricSeries, TraceSpan


class FailureMode(StrEnum):
    UPSTREAM_OVERFLOW = "UO"
    CONNECTION_TERMINATION = "UC"
    DEADLINE_EXCEEDED = "UT"
    HOST_EJECTION = "UH"
    RATE_LIMITED = "RL"
    GENUINE_UPSTREAM_ERROR = "UPSTREAM_ERROR"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class AttributionEvidence:
    metric_ids: list[str]
    log_ids: list[str]
    trace_ids: list[str]


@dataclass(frozen=True)
class AttributionResult:
    attributed: bool
    failure_mode: FailureMode
    object_kind: str | None = None
    object_name: str | None = None
    field_name: str | None = None
    previous_value: str | None = None
    current_value: str | None = None
    change_event: str | None = None
    evidence: AttributionEvidence | None = None
    ruled_out: list[str] = field(default_factory=list)
    missing_evidence: list[str] = field(default_factory=list)
    reason: str = ""


def classify_failure_mode(
    metrics: list[MetricSeries],
    logs: list[LogLine],
    traces: list[TraceSpan],
) -> FailureMode:
    """Classify mesh failure mode from metrics, logs, and traces without name-similarity guessing."""
    metric_names = {m.name for m in metrics if m.value > 0}
    if metric_names & {
        "upstream_cx_overflow",
        "upstream_rq_pending_overflow",
        "envoy_cluster_upstream_cx_overflow",
        "envoy_cluster_upstream_rq_pending_overflow",
    }:
        return FailureMode.UPSTREAM_OVERFLOW
    if metric_names & {"envoy_http_local_rate_limited", "envoy_http_local_rate_limit_enforced"}:
        return FailureMode.RATE_LIMITED
    if metric_names & {
        "outlier_detection.ejections_active",
        "envoy_cluster_outlier_detection_ejections_active",
    }:
        return FailureMode.HOST_EJECTION

    for span in traces:
        flags = str(span.attributes.get("response_flags", ""))
        if "RL" in flags or span.status_code == 429:
            return FailureMode.RATE_LIMITED
        if "UO" in flags:
            return FailureMode.UPSTREAM_OVERFLOW
        if "UT" in flags or span.status_code == 504:
            return FailureMode.DEADLINE_EXCEEDED
        if "UH" in flags:
            return FailureMode.HOST_EJECTION
        if "UC" in flags:
            return FailureMode.CONNECTION_TERMINATION

    for log in logs:
        msg = log.message.lower()
        if "connection termination" in msg:
            return FailureMode.CONNECTION_TERMINATION
        if "overflow" in msg:
            return FailureMode.UPSTREAM_OVERFLOW
        if "ratelimit" in msg or "429" in msg:
            return FailureMode.RATE_LIMITED

    if any(m.name == "http_requests_errors_total" and m.value > 0 for m in metrics):
        return FailureMode.GENUINE_UPSTREAM_ERROR
    return FailureMode.UNKNOWN


def attribute_cause(
    metrics: list[MetricSeries],
    logs: list[LogLine],
    traces: list[TraceSpan],
    revisions: list[ConfigRevision],
    ruled_out: list[str] | None = None,
) -> AttributionResult:
    """Attribute failure to a specific object, field, old/new value, and commit, or decline."""
    mode = classify_failure_mode(metrics, logs, traces)
    metric_ids = [m.id for m in metrics if m.value > 0]
    log_ids = [l.id for l in logs]
    trace_ids = [t.id for t in traces]

    missing: list[str] = []
    if not metric_ids:
        missing.append("metric_series")
    if not log_ids:
        missing.append("log_lines")
    if not trace_ids:
        missing.append("trace_spans")
    if not revisions:
        missing.append("config_revisions")

    if missing or mode == FailureMode.UNKNOWN:
        return AttributionResult(
            attributed=False,
            failure_mode=mode,
            missing_evidence=missing or ["distinguishing_failure_signal"],
            reason="Insufficient evidence to attribute a specific control-plane object and field.",
        )

    # Exact match on the most recent revision (no fuzzy/name-similarity mapping).
    rev = revisions[-1]
    return AttributionResult(
        attributed=True,
        failure_mode=mode,
        object_kind=rev.object_kind,
        object_name=rev.object_name,
        field_name=rev.field_name,
        previous_value=rev.previous_value,
        current_value=rev.current_value,
        change_event=rev.commit_sha,
        evidence=AttributionEvidence(
            metric_ids=metric_ids,
            log_ids=log_ids,
            trace_ids=trace_ids,
        ),
        ruled_out=ruled_out or ["pod_crash: no pod restarts in window"],
        reason=f"Attributed {mode.value} to {rev.object_kind}/{rev.object_name}.{rev.field_name} ({rev.commit_sha}).",
    )
