from __future__ import annotations

import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Float, String, Text, create_engine, select, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker
from sqlalchemy.pool import StaticPool

from cha_bagan.domain.models import (
    ConfigRevision,
    HistoryEvent,
    IdempotencyClass,
    Incident,
    IncidentStatus,
    RemediationPlan,
    Severity,
)

ENV_PATH = Path(__file__).resolve().parents[3] / ".env"


def normalize_database_url(url: str) -> str:
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://") :]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://") :]
    return url


def load_database_url() -> str:
    env_url = os.getenv("DATABASE_URL")
    if not env_url and ENV_PATH.exists():
        for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                continue
            key, val = stripped.split("=", 1)
            if key.strip() == "DATABASE_URL":
                env_url = val.strip().strip("\"'")
                break
    if not env_url:
        raise RuntimeError("DATABASE_URL must be set in environment or backend/.env (hosted PostgreSQL required).")
    return normalize_database_url(env_url)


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
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )


class ObservationRow(Base):
    __tablename__ = "observations"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    kind: Mapped[str] = mapped_column(String(32))
    service: Mapped[str] = mapped_column(String(64), index=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)


class ConfigRevisionRow(Base):
    __tablename__ = "config_revisions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    repository: Mapped[str] = mapped_column(String(128))
    path: Mapped[str] = mapped_column(String(256))
    object_kind: Mapped[str] = mapped_column(String(64))
    object_name: Mapped[str] = mapped_column(String(128), index=True)
    field_name: Mapped[str] = mapped_column(String(256))
    previous_value: Mapped[str] = mapped_column(String(256))
    current_value: Mapped[str] = mapped_column(String(256))
    commit_sha: Mapped[str] = mapped_column(String(64))
    author: Mapped[str] = mapped_column(String(128))
    committed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    message: Mapped[str] = mapped_column(Text)
    is_emergency: Mapped[bool] = mapped_column(Boolean, default=False)


class RemediationPlanRow(Base):
    __tablename__ = "remediation_plans"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    incident_id: Mapped[str] = mapped_column(String(64), index=True)
    actions: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    ladder_level: Mapped[str] = mapped_column(String(64))
    idempotency_class: Mapped[str] = mapped_column(String(32))
    reversibility: Mapped[str] = mapped_column(String(64))
    blast_radius: Mapped[list[str]] = mapped_column(JSON, default=list)
    requires_approval: Mapped[bool] = mapped_column(Boolean)
    approval_state: Mapped[str] = mapped_column(String(32))
    approved_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    rationale: Mapped[str | None] = mapped_column(Text, nullable=True)


class OutboxEventRow(Base):
    __tablename__ = "outbox_events"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    event_type: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(32), default="PENDING")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )


class WorkerHeartbeatRow(Base):
    __tablename__ = "worker_heartbeats"

    worker_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    last_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(32), default="READY")


class SqlAlchemyAuditStore:
    def __init__(self, database_url: str, create_schema: bool = True) -> None:
        normalized = normalize_database_url(database_url)
        kwargs: dict[str, Any] = {"future": True}
        if normalized.startswith("sqlite"):
            kwargs["connect_args"] = {"check_same_thread": False}
            if normalized.endswith(":memory:"):
                kwargs["poolclass"] = StaticPool
        else:
            kwargs["pool_pre_ping"] = True
        self.engine = create_engine(normalized, **kwargs)
        self._session_factory = sessionmaker(self.engine, expire_on_commit=False)
        if create_schema:
            self.ensure_schema()

    def ensure_schema(self) -> None:
        Base.metadata.create_all(self.engine)

    def ping(self) -> bool:
        with self.engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True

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

    def save_observation(self, obs_id: str, kind: str, service: str, ts: datetime, payload: dict[str, Any]) -> None:
        with self._session_factory() as session:
            if session.get(ObservationRow, obs_id) is None:
                session.add(ObservationRow(id=obs_id, kind=kind, service=service, timestamp=ts, payload=payload))
                session.commit()

    def list_observations(self, service: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        with self._session_factory() as session:
            stmt = select(ObservationRow)
            if service:
                stmt = stmt.where(ObservationRow.service == service)
            rows = session.scalars(stmt.order_by(ObservationRow.timestamp).limit(limit)).all()
            return [
                {
                    "id": r.id,
                    "kind": r.kind,
                    "service": r.service,
                    "timestamp": r.timestamp.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "payload": r.payload,
                }
                for r in rows
            ]

    def save_revision(self, rev: ConfigRevision) -> None:
        with self._session_factory() as session:
            if session.get(ConfigRevisionRow, rev.id) is None:
                session.add(
                    ConfigRevisionRow(
                        id=rev.id,
                        repository=rev.repository,
                        path=rev.path,
                        object_kind=rev.object_kind,
                        object_name=rev.object_name,
                        field_name=rev.field_name,
                        previous_value=rev.previous_value,
                        current_value=rev.current_value,
                        commit_sha=rev.commit_sha,
                        author=rev.author,
                        committed_at=rev.committed_at,
                        message=rev.message,
                        is_emergency=rev.is_emergency,
                    )
                )
                session.commit()

    def list_revisions(self, object_name: str | None = None, limit: int = 50) -> list[ConfigRevision]:
        with self._session_factory() as session:
            stmt = select(ConfigRevisionRow)
            if object_name:
                stmt = stmt.where(ConfigRevisionRow.object_name == object_name)
            rows = session.scalars(stmt.order_by(ConfigRevisionRow.committed_at.desc()).limit(limit)).all()
            return [
                ConfigRevision(
                    id=r.id,
                    repository=r.repository,
                    path=r.path,
                    object_kind=r.object_kind,
                    object_name=r.object_name,
                    field_name=r.field_name,
                    previous_value=r.previous_value,
                    current_value=r.current_value,
                    commit_sha=r.commit_sha,
                    author=r.author,
                    committed_at=r.committed_at.replace(tzinfo=UTC)
                    if r.committed_at.tzinfo is None
                    else r.committed_at,
                    message=r.message,
                    is_emergency=r.is_emergency,
                )
                for r in rows
            ]

    def save_plan(self, plan: RemediationPlan, approved_by: str | None = None, rationale: str | None = None) -> None:
        with self._session_factory() as session:
            row = session.get(RemediationPlanRow, plan.id)
            if row is None:
                row = RemediationPlanRow(
                    id=plan.id,
                    incident_id=plan.incident_id,
                    actions=plan.actions,
                    ladder_level=plan.ladder_level,
                    idempotency_class=plan.idempotency_class.value,
                    reversibility=plan.reversibility,
                    blast_radius=plan.blast_radius,
                    requires_approval=plan.requires_approval,
                    approval_state=plan.approval_state,
                    approved_by=approved_by,
                    rationale=rationale,
                )
                session.add(row)
            else:
                row.actions = plan.actions
                row.approval_state = plan.approval_state
                row.approved_by = approved_by
                row.rationale = rationale
            session.commit()

    def get_latest_plan(self, incident_id: str) -> RemediationPlan | None:
        with self._session_factory() as session:
            row = session.scalars(
                select(RemediationPlanRow).where(RemediationPlanRow.incident_id == incident_id)
            ).first()
            if row is None:
                return None
            return RemediationPlan(
                id=row.id,
                incident_id=row.incident_id,
                actions=list(row.actions or []),
                ladder_level=row.ladder_level,
                idempotency_class=IdempotencyClass(row.idempotency_class),
                reversibility=row.reversibility,
                blast_radius=list(row.blast_radius or []),
                requires_approval=row.requires_approval,
                approval_state=row.approval_state,
            )

    def record_worker_heartbeat(self, worker_id: str, now_utc: datetime | None = None, status: str = "READY") -> None:
        ts = now_utc or datetime.now(UTC)
        with self._session_factory() as session:
            row = session.get(WorkerHeartbeatRow, worker_id)
            if row is None:
                session.add(WorkerHeartbeatRow(worker_id=worker_id, last_seen=ts, status=status))
            else:
                row.last_seen = ts
                row.status = status
            session.commit()

    def get_worker_heartbeat_age_s(self, now_utc: datetime | None = None) -> float | None:
        now = now_utc or datetime.now(UTC)
        with self._session_factory() as session:
            row = session.scalars(
                select(WorkerHeartbeatRow).order_by(WorkerHeartbeatRow.last_seen.desc())
            ).first()
            if row is None:
                return None
            last = row.last_seen.replace(tzinfo=UTC) if row.last_seen.tzinfo is None else row.last_seen
            return max(0.0, (now - last).total_seconds())

    def enqueue_outbox(self, event_id: str, event_type: str, payload: dict[str, Any]) -> None:
        with self._session_factory() as session:
            if session.get(OutboxEventRow, event_id) is None:
                session.add(
                    OutboxEventRow(
                        id=event_id,
                        event_type=event_type,
                        payload=payload,
                        status="PENDING",
                        created_at=datetime.now(UTC),
                    )
                )
                session.commit()

    def claim_pending_outbox(self, limit: int = 10) -> list[dict[str, Any]]:
        with self._session_factory() as session:
            stmt = (
                select(OutboxEventRow)
                .where(OutboxEventRow.status == "PENDING")
                .order_by(OutboxEventRow.created_at)
                .limit(limit)
            )
            if not str(self.engine.url).startswith("sqlite"):
                stmt = stmt.with_for_update(skip_locked=True)
            rows = session.scalars(stmt).all()
            claimed: list[dict[str, Any]] = []
            for r in rows:
                r.status = "PROCESSING"
                claimed.append(
                    {
                        "id": r.id,
                        "event_type": r.event_type,
                        "payload": r.payload,
                        "created_at": r.created_at.replace(tzinfo=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
                        if r.created_at.tzinfo is None
                        else r.created_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    }
                )
            session.commit()
            return claimed

    def mark_outbox_done(self, event_id: str) -> None:
        with self._session_factory() as session:
            row = session.get(OutboxEventRow, event_id)
            if row is not None:
                row.status = "DONE"
                session.commit()

    def requeue_stuck_outbox(self) -> int:
        with self._session_factory() as session:
            rows = session.scalars(select(OutboxEventRow).where(OutboxEventRow.status == "PROCESSING")).all()
            for r in rows:
                r.status = "PENDING"
            session.commit()
            return len(rows)

    def pending_outbox_count(self) -> int:
        with self._session_factory() as session:
            return len(session.scalars(select(OutboxEventRow).where(OutboxEventRow.status == "PENDING")).all())

    def list_outbox_events(self, last_event_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        with self._session_factory() as session:
            rows = session.scalars(select(OutboxEventRow).order_by(OutboxEventRow.created_at)).all()
            if last_event_id:
                ids = [r.id for r in rows]
                if last_event_id in ids:
                    rows = rows[ids.index(last_event_id) + 1 :]
            return [
                {
                    "id": r.id,
                    "type": r.event_type,
                    "timestamp": r.created_at.replace(tzinfo=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
                    if r.created_at.tzinfo is None
                    else r.created_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "request_id": r.payload.get("request_id", "req_outbox"),
                    "version": "v1",
                    "payload": r.payload,
                }
                for r in rows[:limit]
            ]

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
