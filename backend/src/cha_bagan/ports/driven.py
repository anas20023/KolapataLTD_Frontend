from __future__ import annotations

from datetime import datetime
from typing import Any, Protocol

from cha_bagan.domain.models import (
    ConfigRevision,
    HistoryEvent,
    Incident,
    LogLine,
    MetricSeries,
    RequestObservation,
    TraceSpan,
)


class MetricsQuery(Protocol):
    def query_requests(self, window_start: datetime, window_end: datetime) -> list[RequestObservation]: ...
    def query_series(self, name: str, window_start: datetime, window_end: datetime) -> list[MetricSeries]: ...


class LogQuery(Protocol):
    def query_logs(self, service: str, window_start: datetime, window_end: datetime) -> list[LogLine]: ...


class TraceQuery(Protocol):
    def query_traces(self, service: str, window_start: datetime, window_end: datetime) -> list[TraceSpan]: ...


class ChangeEvent(Protocol):
    def list_revisions(self, repository_path: str | None = None) -> list[ConfigRevision]: ...


class Remediation(Protocol):
    def apply_action(self, action: dict[str, Any], idempotency_key: str) -> dict[str, Any]: ...


class Reasoning(Protocol):
    def attribute_cause(self, context: dict[str, Any]) -> dict[str, Any]: ...


class Notification(Protocol):
    def notify(self, channel: str, payload: dict[str, Any]) -> None: ...


class AuditStore(Protocol):
    def save_incident(self, incident: Incident) -> None: ...
    def get_incident(self, incident_id: str) -> Incident | None: ...
    def list_incidents(self) -> list[Incident]: ...
    def append_history(self, event: HistoryEvent) -> None: ...
    def get_history(self, entity_id: str) -> list[HistoryEvent]: ...


class Clock(Protocol):
    def now_utc(self) -> datetime: ...
