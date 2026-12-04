from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any


class IncidentStatus(StrEnum):
    DETECTED = "DETECTED"
    ATTRIBUTING = "ATTRIBUTING"
    ATTRIBUTED = "ATTRIBUTED"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    PLANNING = "PLANNING"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    EXECUTING = "EXECUTING"
    VERIFYING = "VERIFYING"
    RESOLVED = "RESOLVED"
    ESCALATED = "ESCALATED"


class Severity(StrEnum):
    SEV_1 = "SEV-1"
    SEV_2 = "SEV-2"
    SEV_3 = "SEV-3"
    UNATTRIBUTED = "UNATTRIBUTED"


class AutonomyLevel(StrEnum):
    L0 = "L0"
    L1 = "L1"
    L2 = "L2"
    L3 = "L3"


class IdempotencyClass(StrEnum):
    IDEMPOTENT = "idempotent"
    NON_IDEMPOTENT = "non-idempotent"
    IRREVERSIBLE = "irreversible"


@dataclass(frozen=True)
class RequestObservation:
    id: str
    timestamp: datetime
    route: str
    service: str
    outcome: str
    attempt_number: int
    is_canary: bool
    mesh_rejected: bool
    latency_ms: float


@dataclass(frozen=True)
class MetricSeries:
    id: str
    name: str
    labels: dict[str, str]
    window_start: datetime
    window_end: datetime
    value: float


@dataclass(frozen=True)
class LogLine:
    id: str
    timestamp: datetime
    service: str
    level: str
    message: str
    trace_id: str


@dataclass(frozen=True)
class TraceSpan:
    id: str
    trace_id: str
    span_id: str
    parent_span_id: str | None
    service: str
    span_kind: str
    status_code: str | int
    attributes: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ConfigRevision:
    id: str
    repository: str
    path: str
    object_kind: str
    object_name: str
    field_name: str
    previous_value: str
    current_value: str
    commit_sha: str
    author: str
    committed_at: datetime
    message: str
    is_emergency: bool = False


@dataclass
class HistoryEvent:
    id: str
    entity_id: str
    event_type: str
    actor: str
    timestamp: datetime
    note: str


@dataclass
class RemediationPlan:
    id: str
    incident_id: str
    actions: list[dict[str, Any]]
    ladder_level: str
    idempotency_class: IdempotencyClass
    reversibility: str
    blast_radius: list[str]
    requires_approval: bool
    approval_state: str = "PENDING"


@dataclass
class Incident:
    id: str
    summary: str
    severity: Severity
    severity_reason: str
    status: IncidentStatus
    attributed_cause: dict[str, Any] | None = None
    blast_radius: list[str] = field(default_factory=list)
    error_budget_consumed: float = 0.0
    error_budget_remaining: float = 1.0
