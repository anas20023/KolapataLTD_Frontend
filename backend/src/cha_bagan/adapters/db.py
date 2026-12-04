from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import JSON, DateTime, Float, String, Text, create_engine, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker
from sqlalchemy.pool import StaticPool

from cha_bagan.domain.models import HistoryEvent, Incident, IncidentStatus, Severity


class Base(DeclarativeBase):
    pass


class IncidentRow(Base):
    __tablename__ = "incidents"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    summary: Mapped[str] = mapped_column(Text)
    severity: Mapped[str] = mapped_column(String(32))
    severity_reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32))
    attributed_cause: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    blast_radius: Mapped[list[str]] = mapped_column(JSON, default=list)
    error_budget_consumed: Mapped[float] = mapped_column(Float, default=0.0)
    error_budget_remaining: Mapped[float] = mapped_column(Float, default=1.0)


class HistoryEventRow(Base):
    __tablename__ = "history_events"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    entity_id: Mapped[str] = mapped_column(String(64), index=True)
    event_type: Mapped[str] = mapped_column(String(64))
    actor: Mapped[str] = mapped_column(String(128))
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    note: Mapped[str] = mapped_column(Text)


class IdempotencyKeyRow(Base):
    __tablename__ = "idempotency_keys"

    key: Mapped[str] = mapped_column(String(128), primary_key=True)
    result: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )


class SqlAlchemyAuditStore:
    def __init__(self, database_url: str) -> None:
        kwargs: dict[str, Any] = {"future": True}
        if database_url.startswith("sqlite"):
            kwargs["connect_args"] = {"check_same_thread": False}
            if database_url.endswith(":memory:"):
                kwargs["poolclass"] = StaticPool
        self.engine = create_engine(database_url, **kwargs)
        Base.metadata.create_all(self.engine)
        self._session_factory = sessionmaker(self.engine, expire_on_commit=False)

    def save_incident(self, incident: Incident) -> None:
        with self._session_factory() as session:
            row = session.get(IncidentRow, incident.id)
            if row is None:
                row = IncidentRow(
                    id=incident.id,
                    summary=incident.summary,
                    severity=incident.severity.value,
                    severity_reason=incident.severity_reason,
                    status=incident.status.value,
                    attributed_cause=incident.attributed_cause,
                    blast_radius=incident.blast_radius,
                    error_budget_consumed=incident.error_budget_consumed,
                    error_budget_remaining=incident.error_budget_remaining,
                )
                session.add(row)
            else:
                row.summary = incident.summary
                row.severity = incident.severity.value
                row.severity_reason = incident.severity_reason
                row.status = incident.status.value
                row.attributed_cause = incident.attributed_cause
                row.blast_radius = incident.blast_radius
                row.error_budget_consumed = incident.error_budget_consumed
                row.error_budget_remaining = incident.error_budget_remaining
            session.commit()

    def get_incident(self, incident_id: str) -> Incident | None:
        with self._session_factory() as session:
            row = session.get(IncidentRow, incident_id)
            return self._to_incident(row) if row else None

    def list_incidents(self) -> list[Incident]:
        with self._session_factory() as session:
            rows = session.scalars(select(IncidentRow)).all()
            return [self._to_incident(r) for r in rows]

    def append_history(self, event: HistoryEvent) -> None:
        with self._session_factory() as session:
            session.add(
                HistoryEventRow(
                    id=event.id,
                    entity_id=event.entity_id,
                    event_type=event.event_type,
                    actor=event.actor,
                    timestamp=event.timestamp,
                    note=event.note,
                )
            )
            session.commit()

    def get_history(self, entity_id: str) -> list[HistoryEvent]:
        with self._session_factory() as session:
            rows = session.scalars(
                select(HistoryEventRow)
                .where(HistoryEventRow.entity_id == entity_id)
                .order_by(HistoryEventRow.timestamp)
            ).all()
            return [
                HistoryEvent(
                    id=r.id,
                    entity_id=r.entity_id,
                    event_type=r.event_type,
                    actor=r.actor,
                    timestamp=r.timestamp,
                    note=r.note,
                )
                for r in rows
            ]

    def get_idempotency_result(self, key: str) -> dict[str, Any] | None:
        with self._session_factory() as session:
            row = session.get(IdempotencyKeyRow, key)
            return row.result if row else None

    def save_idempotency_result(self, key: str, result: dict[str, Any]) -> None:
        with self._session_factory() as session:
            if session.get(IdempotencyKeyRow, key) is None:
                session.add(IdempotencyKeyRow(key=key, result=result))
                session.commit()

    @staticmethod
    def _to_incident(row: IncidentRow) -> Incident:
        return Incident(
            id=row.id,
            summary=row.summary,
            severity=Severity(row.severity),
            severity_reason=row.severity_reason,
            status=IncidentStatus(row.status),
            attributed_cause=row.attributed_cause,
            blast_radius=list(row.blast_radius or []),
            error_budget_consumed=row.error_budget_consumed,
            error_budget_remaining=row.error_budget_remaining,
        )
