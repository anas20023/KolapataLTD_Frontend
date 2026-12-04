from __future__ import annotations

from datetime import datetime, timezone

from cha_bagan.domain.models import HistoryEvent, Incident


class SystemClock:
    def now_utc(self) -> datetime:
        return datetime.now(timezone.utc)


class InMemoryAuditStore:
    def __init__(self) -> None:
        self._incidents: dict[str, Incident] = {}
        self._history: list[HistoryEvent] = []

    def save_incident(self, incident: Incident) -> None:
        self._incidents[incident.id] = incident

    def get_incident(self, incident_id: str) -> Incident | None:
        return self._incidents.get(incident_id)

    def list_incidents(self) -> list[Incident]:
        return list(self._incidents.values())

    def append_history(self, event: HistoryEvent) -> None:
        self._history.append(event)

    def get_history(self, entity_id: str) -> list[HistoryEvent]:
        return [e for e in self._history if e.entity_id == entity_id]
