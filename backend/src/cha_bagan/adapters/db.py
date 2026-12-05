from __future__ import annotations

import hashlib
import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    Integer,
    String,
    Text,
    create_engine,
    func,
    or_,
    select,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker
from sqlalchemy.pool import StaticPool

from cha_bagan.domain.models import (
    AutonomyLevel,
    ConfigRevision,
    HistoryEvent,
    IdempotencyClass,
    Incident,
    IncidentStatus,
    RemediationPlan,
    Severity,
)

ENV_PATH = Path(__file__).resolve().parents[3] / ".env"
load_dotenv(ENV_PATH, override=False)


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


def compute_action_digest(actions: list[dict[str, Any]], ladder_level: str) -> str:
    canonical = json.dumps({"actions": actions, "ladder_level": ladder_level}, sort_keys=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


class Base(DeclarativeBase):
    pass


class PlatformSettingsRow(Base):
    __tablename__ = "platform_settings"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    autonomy_level: Mapped[str] = mapped_column(String(16), default="L1")
    kill_switch_engaged: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_by: Mapped[str] = mapped_column(String(128), default="system")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class SimulationRunRow(Base):
    __tablename__ = "simulation_runs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    seed_incident_id: Mapped[str] = mapped_column(String(64), index=True)
    incident_id: Mapped[str] = mapped_column(String(64), index=True)
    scenario_ref: Mapped[str] = mapped_column(String(32))
    sim_clock_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    phase: Mapped[str] = mapped_column(String(32), default="pre_action")
    status: Mapped[str] = mapped_column(String(32), default="ACTIVE")
    adapter_mode: Mapped[str] = mapped_column(String(32), default="fixture")
    controller_state: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class AgentRunRow(Base):
    __tablename__ = "agent_runs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    incident_id: Mapped[str] = mapped_column(String(64), index=True)
    adapter: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(32))
    steps_used: Mapped[int] = mapped_column(Integer, default=0)
    max_steps: Mapped[int] = mapped_column(Integer, default=12)
    tool_calls_used: Mapped[int] = mapped_column(Integer, default=0)
    max_tool_calls: Mapped[int] = mapped_column(Integer, default=30)
    tokens_used: Mapped[int] = mapped_column(Integer, default=0)
    max_tokens: Mapped[int] = mapped_column(Integer, default=60000)
    termination_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    injection_flags: Mapped[list[str]] = mapped_column(JSON, default=list)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AgentStepRow(Base):
    __tablename__ = "agent_steps"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    agent_run_id: Mapped[str] = mapped_column(String(64), index=True)
    step_number: Mapped[int] = mapped_column(Integer)
    tool: Mapped[str] = mapped_column(String(64))
    arguments: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    result: Mapped[str] = mapped_column(Text)
    evidence_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    rag_chunk_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    guardrail_decisions: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    reasoning_summary: Mapped[str] = mapped_column(Text)
    tokens: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class OperatorCorrectionRow(Base):
    __tablename__ = "operator_corrections"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    incident_id: Mapped[str] = mapped_column(String(64), index=True)
    run_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    original_cause: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    corrected_cause: Mapped[dict[str, Any]] = mapped_column(JSON)
    evidence_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    actor: Mapped[str] = mapped_column(String(128))
    rationale: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class SagaStepRow(Base):
    __tablename__ = "saga_steps"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    incident_id: Mapped[str] = mapped_column(String(64), index=True)
    plan_id: Mapped[str] = mapped_column(String(64))
    step_order: Mapped[int] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(32))
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class IncidentRow(Base):
    __tablename__ = "incidents"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    summary: Mapped[str] = mapped_column(Text)
    severity: Mapped[str] = mapped_column(String(32))
    severity_reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32))
    version: Mapped[int] = mapped_column(Integer, default=1)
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
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class ObservationRow(Base):
    __tablename__ = "observations"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    kind: Mapped[str] = mapped_column(String(32))
    service: Mapped[str] = mapped_column(String(64), index=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)
    run_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    phase: Mapped[str] = mapped_column(String(32), default="pre_action")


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
    run_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    source: Mapped[str] = mapped_column(String(32), default="git")


class RemediationPlanRow(Base):
    __tablename__ = "remediation_plans"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    incident_id: Mapped[str] = mapped_column(String(64), index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    actions: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    ladder_level: Mapped[str] = mapped_column(String(64))
    idempotency_class: Mapped[str] = mapped_column(String(32))
    reversibility: Mapped[str] = mapped_column(String(64))
    blast_radius: Mapped[list[str]] = mapped_column(JSON, default=list)
    requires_approval: Mapped[bool] = mapped_column(Boolean)
    approval_state: Mapped[str] = mapped_column(String(32))
    action_digest: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    rationale: Mapped[str | None] = mapped_column(Text, nullable=True)


class OutboxEventRow(Base):
    __tablename__ = "outbox_events"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    event_type: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(32), default="PENDING")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class WorkerHeartbeatRow(Base):
    __tablename__ = "worker_heartbeats"

    worker_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    last_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(32), default="READY")


class SloConfigRow(Base):
    __tablename__ = "slo_configs"

    service_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    objective: Mapped[float] = mapped_column(Float, default=0.999)
    version: Mapped[int] = mapped_column(Integer, default=1)
    updated_by: Mapped[str] = mapped_column(String(128), default="system")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class AutonomousConfigRow(Base):
    __tablename__ = "autonomous_configs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    mode: Mapped[str] = mapped_column(String(32), default="sequential")
    interval_seconds: Mapped[float] = mapped_column(Float, default=60.0)
    sequential_cursor: Mapped[int] = mapped_column(Integer, default=0)
    logical_clock_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))
    last_fault_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cycle_count: Mapped[int] = mapped_column(Integer, default=0)
    last_summary: Mapped[str] = mapped_column(Text, default="idle")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class VerificationResultRow(Base):
    __tablename__ = "verification_results"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    incident_id: Mapped[str] = mapped_column(String(64), index=True)
    recovered: Mapped[bool] = mapped_column(Boolean)
    cause_removed: Mapped[bool] = mapped_column(Boolean)
    symptom_resolved: Mapped[bool] = mapped_column(Boolean)
    hold_satisfied: Mapped[bool] = mapped_column(Boolean)
    metastable_retry_storm: Mapped[bool] = mapped_column(Boolean, default=False)
    proposed_next_step: Mapped[str] = mapped_column(Text, default="")
    summary: Mapped[str] = mapped_column(Text)
    verified_by: Mapped[str] = mapped_column(String(128), default="verifier")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class SqlAlchemyAuditStore:
    def __init__(self, database_url: str, create_schema: bool = True) -> None:
        normalized = normalize_database_url(database_url)
        kwargs: dict[str, Any] = {"future": True}
        if normalized.startswith("sqlite"):
            kwargs["connect_args"] = {"check_same_thread": False}
            if normalized.endswith(":memory:"):
                kwargs["poolclass"] = StaticPool
        else:
            kwargs["pool_size"] = 10
            kwargs["max_overflow"] = 10
            kwargs["pool_recycle"] = 180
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

    @staticmethod
    def _format_settings_row(row: PlatformSettingsRow) -> dict[str, Any]:
        ts = row.updated_at.replace(tzinfo=UTC) if row.updated_at.tzinfo is None else row.updated_at
        return {
            "autonomy": AutonomyLevel(row.autonomy_level),
            "kill_switch_engaged": row.kill_switch_engaged,
            "updated_by": row.updated_by,
            "updated_at": ts.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }

    def get_platform_settings(self) -> dict[str, Any]:
        default_level = os.getenv("DEFAULT_AUTONOMY") or os.getenv("DEFAULT_AUTONOMY_LEVEL", "L1")
        default_kill = os.getenv("KILL_SWITCH", "false").lower() == "true"
        with self._session_factory() as session:
            row = session.get(PlatformSettingsRow, "global")
            if row is None:
                row = PlatformSettingsRow(
                    id="global",
                    autonomy_level=default_level,
                    kill_switch_engaged=default_kill,
                    updated_by="system",
                    updated_at=datetime.now(UTC),
                )
                session.add(row)
                session.commit()
            return self._format_settings_row(row)

    def set_kill_switch(self, engaged: bool, actor: str = "operator") -> dict[str, Any]:
        with self._session_factory() as session:
            row = session.get(PlatformSettingsRow, "global")
            now = datetime.now(UTC)
            if row is None:
                row = PlatformSettingsRow(
                    id="global",
                    autonomy_level=AutonomyLevel.L0.value if engaged else AutonomyLevel.L1.value,
                    kill_switch_engaged=engaged,
                    updated_by=actor,
                    updated_at=now,
                )
                session.add(row)
            else:
                row.kill_switch_engaged = engaged
                if engaged:
                    row.autonomy_level = AutonomyLevel.L0.value
                row.updated_by = actor
                row.updated_at = now
            session.commit()
            return {
                "autonomy": AutonomyLevel(row.autonomy_level),
                "kill_switch_engaged": row.kill_switch_engaged,
                "updated_by": row.updated_by,
                "updated_at": row.updated_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            }

    def set_autonomy(self, level: AutonomyLevel, actor: str = "operator") -> dict[str, Any]:
        with self._session_factory() as session:
            row = session.get(PlatformSettingsRow, "global")
            now = datetime.now(UTC)
            if row is None:
                row = PlatformSettingsRow(
                    id="global",
                    autonomy_level=level.value,
                    kill_switch_engaged=False,
                    updated_by=actor,
                    updated_at=now,
                )
                session.add(row)
            else:
                row.autonomy_level = level.value
                row.updated_by = actor
                row.updated_at = now
            session.commit()
            return {
                "autonomy": AutonomyLevel(row.autonomy_level),
                "kill_switch_engaged": row.kill_switch_engaged,
                "updated_by": row.updated_by,
                "updated_at": row.updated_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            }

    def save_incident(self, incident: Incident, bump_version: bool = True) -> None:
        with self._session_factory() as session:
            row = session.get(IncidentRow, incident.id)
            if row is None:
                row = IncidentRow(
                    id=incident.id,
                    summary=incident.summary,
                    severity=incident.severity.value,
                    severity_reason=incident.severity_reason,
                    status=incident.status.value,
                    version=1,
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
                if bump_version:
                    row.version = (row.version or 1) + 1
                row.attributed_cause = incident.attributed_cause
                row.blast_radius = incident.blast_radius
                row.error_budget_consumed = incident.error_budget_consumed
                row.error_budget_remaining = incident.error_budget_remaining
            session.commit()

    def get_incident(self, incident_id: str) -> Incident | None:
        with self._session_factory() as session:
            row = session.get(IncidentRow, incident_id)
            return self._to_incident(row) if row else None

    def get_incident_version(self, incident_id: str) -> int:
        with self._session_factory() as session:
            row = session.get(IncidentRow, incident_id)
            return row.version if row and row.version else 1

    def list_incidents(self) -> list[Incident]:
        with self._session_factory() as session:
            rows = session.scalars(select(IncidentRow)).all()
            return [self._to_incident(r) for r in rows]

    def append_history(self, event: HistoryEvent) -> None:
        with self._session_factory() as session:
            if session.get(HistoryEventRow, event.id) is None:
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
            stmt = select(HistoryEventRow)
            if entity_id != "all":
                stmt = stmt.where(HistoryEventRow.entity_id == entity_id)
            rows = session.scalars(stmt.order_by(HistoryEventRow.timestamp.desc())).all()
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

    def actions_in_last_hour(self, now_utc: datetime | None = None) -> int:
        cutoff = (now_utc or datetime.now(UTC)) - timedelta(hours=1)
        with self._session_factory() as session:
            rows = session.scalars(
                select(HistoryEventRow).where(
                    HistoryEventRow.event_type == "action_executed",
                    HistoryEventRow.timestamp >= cutoff,
                )
            ).all()
            return len(rows)

    def get_idempotency_result(self, key: str) -> dict[str, Any] | None:
        with self._session_factory() as session:
            row = session.get(IdempotencyKeyRow, key)
            return row.result if row else None

    def save_idempotency_result(self, key: str, result: dict[str, Any]) -> None:
        with self._session_factory() as session:
            if session.get(IdempotencyKeyRow, key) is None:
                session.add(IdempotencyKeyRow(key=key, result=result))
                session.commit()

    def save_observation(
        self,
        obs_id: str,
        kind: str,
        service: str,
        ts: datetime,
        payload: dict[str, Any],
        run_id: str | None = None,
        phase: str = "pre_action",
    ) -> None:
        with self._session_factory() as session:
            if session.get(ObservationRow, obs_id) is None:
                session.add(
                    ObservationRow(
                        id=obs_id,
                        kind=kind,
                        service=service,
                        timestamp=ts,
                        payload=payload,
                        run_id=run_id,
                        phase=phase,
                    )
                )
                session.commit()

    def list_observations(
        self,
        service: str | None = None,
        limit: int = 50,
        kind: str | None = None,
        run_id: str | None = None,
        phase: str | None = None,
        max_ts: datetime | None = None,
    ) -> list[dict[str, Any]]:
        with self._session_factory() as session:
            stmt = select(ObservationRow)
            if service:
                stmt = stmt.where(ObservationRow.service == service)
            if kind:
                stmt = stmt.where(ObservationRow.kind == kind)
            if run_id == "":
                stmt = stmt.where(ObservationRow.run_id.is_(None))
            elif run_id is not None:
                stmt = stmt.where(ObservationRow.run_id == run_id)
            if phase is not None:
                stmt = stmt.where(ObservationRow.phase == phase)
            if max_ts is not None:
                stmt = stmt.where(ObservationRow.timestamp <= max_ts)
            rows = session.scalars(stmt.order_by(ObservationRow.timestamp).limit(limit)).all()
            return [
                {
                    "id": r.id,
                    "kind": r.kind,
                    "service": r.service,
                    "timestamp": r.timestamp.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "payload": r.payload,
                    "run_id": r.run_id,
                    "phase": r.phase,
                }
                for r in rows
            ]

    def save_revision(
        self,
        rev: ConfigRevision,
        run_id: str | None = None,
        source: str = "git",
    ) -> None:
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
                        run_id=run_id,
                        source=source,
                    )
                )
                session.commit()

    def list_revisions(
        self,
        object_name: str | None = None,
        limit: int = 50,
        source: str | None = None,
        run_id: str | None = None,
        max_ts: datetime | None = None,
    ) -> list[ConfigRevision]:
        with self._session_factory() as session:
            stmt = select(ConfigRevisionRow)
            if object_name:
                stmt = stmt.where(ConfigRevisionRow.object_name == object_name)
            if source:
                stmt = stmt.where(ConfigRevisionRow.source == source)
            if run_id == "":
                stmt = stmt.where(ConfigRevisionRow.run_id.is_(None))
            elif run_id is not None:
                stmt = stmt.where(ConfigRevisionRow.run_id == run_id)
            if max_ts is not None:
                stmt = stmt.where(ConfigRevisionRow.committed_at <= max_ts)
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

    def list_revisions_meta(
        self,
        source: str | None = None,
        object_name: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        with self._session_factory() as session:
            stmt = select(ConfigRevisionRow)
            if source:
                stmt = stmt.where(ConfigRevisionRow.source == source)
            if object_name:
                stmt = stmt.where(ConfigRevisionRow.object_name == object_name)
            rows = session.scalars(stmt.order_by(ConfigRevisionRow.committed_at.desc()).limit(limit)).all()
            return [
                {
                    "id": r.id,
                    "source": r.source,
                    "object_kind": r.object_kind,
                    "object_name": r.object_name,
                    "field_name": r.field_name,
                    "previous_value": r.previous_value,
                    "current_value": r.current_value,
                    "commit_sha": r.commit_sha,
                    "author": r.author,
                    "committed_at": r.committed_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "message": r.message,
                    "is_emergency": r.is_emergency,
                    "repository": r.repository,
                    "path": r.path,
                }
                for r in rows
            ]

    def save_plan(
        self,
        plan: RemediationPlan,
        approved_by: str | None = None,
        rationale: str | None = None,
        version: int = 1,
    ) -> None:
        digest = compute_action_digest(plan.actions, plan.ladder_level)
        with self._session_factory() as session:
            row = session.get(RemediationPlanRow, plan.id)
            if row is None:
                max_ver = session.scalar(
                    select(func.max(RemediationPlanRow.version)).where(
                        RemediationPlanRow.incident_id == plan.incident_id
                    )
                )
                effective_ver = max(version, (max_ver or 0) + 1) if max_ver is not None else version
                row = RemediationPlanRow(
                    id=plan.id,
                    incident_id=plan.incident_id,
                    version=effective_ver,
                    actions=plan.actions,
                    ladder_level=plan.ladder_level,
                    idempotency_class=plan.idempotency_class.value,
                    reversibility=plan.reversibility,
                    blast_radius=plan.blast_radius,
                    requires_approval=plan.requires_approval,
                    approval_state=plan.approval_state,
                    action_digest=digest,
                    approved_by=approved_by,
                    rationale=rationale,
                )
                session.add(row)
            else:
                row.actions = plan.actions
                row.approval_state = plan.approval_state
                row.action_digest = digest
                row.approved_by = approved_by
                row.rationale = rationale
            session.commit()

    def get_latest_plan(self, incident_id: str) -> RemediationPlan | None:
        with self._session_factory() as session:
            row = session.scalars(
                select(RemediationPlanRow)
                .where(RemediationPlanRow.incident_id == incident_id)
                .order_by(RemediationPlanRow.version.desc())
            ).first()
            return self._to_plan(row) if row else None

    def get_plan_row(self, plan_id: str) -> dict[str, Any] | None:
        with self._session_factory() as session:
            row = session.get(RemediationPlanRow, plan_id)
            if row is None:
                return None
            return {
                "id": row.id,
                "incident_id": row.incident_id,
                "version": row.version,
                "actions": list(row.actions or []),
                "ladder_level": row.ladder_level,
                "idempotency_class": row.idempotency_class,
                "reversibility": row.reversibility,
                "blast_radius": list(row.blast_radius or []),
                "requires_approval": row.requires_approval,
                "approval_state": row.approval_state,
                "action_digest": row.action_digest or compute_action_digest(list(row.actions or []), row.ladder_level),
                "approved_by": row.approved_by,
                "rationale": row.rationale,
            }

    def list_all_plans(self) -> list[dict[str, Any]]:
        with self._session_factory() as session:
            rows = session.scalars(
                select(RemediationPlanRow)
                .where(RemediationPlanRow.incident_id.in_(select(IncidentRow.id)))
                .order_by(RemediationPlanRow.version.desc())
            ).all()
            seen_incs: set[str] = set()
            latest_rows: list[RemediationPlanRow] = []
            for r in rows:
                if r.incident_id not in seen_incs:
                    seen_incs.add(r.incident_id)
                    latest_rows.append(r)
            rows = latest_rows
            return [
                {
                    "id": r.id,
                    "incident_id": r.incident_id,
                    "version": r.version,
                    "actions": list(r.actions or []),
                    "ladder_level": r.ladder_level,
                    "idempotency_class": r.idempotency_class,
                    "reversibility": r.reversibility,
                    "blast_radius": list(r.blast_radius or []),
                    "requires_approval": r.requires_approval,
                    "approval_state": r.approval_state,
                    "action_digest": r.action_digest or compute_action_digest(list(r.actions or []), r.ladder_level),
                    "approved_by": r.approved_by,
                    "rationale": r.rationale,
                }
                for r in rows
            ]

    def create_simulation_run(
        self,
        *,
        run_id: str,
        seed_incident_id: str,
        incident_id: str,
        scenario_ref: str,
        sim_clock_utc: datetime,
        adapter_mode: str,
        controller_state: dict[str, Any],
    ) -> dict[str, Any]:
        with self._session_factory() as session:
            row = SimulationRunRow(
                id=run_id,
                seed_incident_id=seed_incident_id,
                incident_id=incident_id,
                scenario_ref=scenario_ref,
                sim_clock_utc=sim_clock_utc,
                phase="pre_action",
                status="ACTIVE",
                adapter_mode=adapter_mode,
                controller_state=controller_state,
                created_at=datetime.now(UTC),
            )
            session.add(row)
            session.commit()
            return self._to_sim_run(row)

    def get_simulation_run_for_incident(self, incident_id: str) -> dict[str, Any] | None:
        with self._session_factory() as session:
            row = session.scalars(
                select(SimulationRunRow)
                .where(SimulationRunRow.incident_id == incident_id)
                .order_by(SimulationRunRow.created_at.desc())
            ).first()
            return self._to_sim_run(row) if row else None

    def get_simulation_run(self, run_id: str) -> dict[str, Any] | None:
        with self._session_factory() as session:
            row = session.get(SimulationRunRow, run_id)
            return self._to_sim_run(row) if row else None

    def advance_simulation_phase(self, run_id: str, phase: str, new_clock_utc: datetime | None = None) -> dict[str, Any] | None:
        with self._session_factory() as session:
            row = session.get(SimulationRunRow, run_id)
            if row is None:
                return None
            row.phase = phase
            if new_clock_utc is not None:
                row.sim_clock_utc = new_clock_utc
            session.commit()
            return self._to_sim_run(row)

    def save_agent_run(self, run: dict[str, Any]) -> None:
        with self._session_factory() as session:
            row = session.get(AgentRunRow, run["id"])
            if row is None:
                row = AgentRunRow(
                    id=run["id"],
                    run_id=run.get("run_id"),
                    incident_id=run["incident_id"],
                    adapter=run["adapter"],
                    status=run["status"],
                    steps_used=run.get("steps_used", 0),
                    max_steps=run.get("max_steps", 12),
                    tool_calls_used=run.get("tool_calls_used", 0),
                    max_tool_calls=run.get("max_tool_calls", 30),
                    tokens_used=run.get("tokens_used", 0),
                    max_tokens=run.get("max_tokens", 60000),
                    termination_reason=run.get("termination_reason"),
                    injection_flags=run.get("injection_flags", []),
                    started_at=run.get("started_at", datetime.now(UTC)),
                    finished_at=run.get("finished_at"),
                )
                session.add(row)
            else:
                row.status = run["status"]
                row.steps_used = run.get("steps_used", row.steps_used)
                row.tool_calls_used = run.get("tool_calls_used", row.tool_calls_used)
                row.tokens_used = run.get("tokens_used", row.tokens_used)
                row.termination_reason = run.get("termination_reason", row.termination_reason)
                row.injection_flags = run.get("injection_flags", row.injection_flags)
                row.finished_at = run.get("finished_at", row.finished_at)
            session.commit()

    def get_agent_run(self, agent_run_id: str) -> dict[str, Any] | None:
        with self._session_factory() as session:
            row = session.get(AgentRunRow, agent_run_id)
            return self._to_agent_run(row) if row else None

    def list_agent_runs(self, incident_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        with self._session_factory() as session:
            stmt = select(AgentRunRow)
            if incident_id:
                stmt = stmt.where(AgentRunRow.incident_id == incident_id)
            rows = session.scalars(stmt.order_by(AgentRunRow.started_at.desc()).limit(limit)).all()
            return [self._to_agent_run(r) for r in rows]

    def save_agent_step(self, step: dict[str, Any]) -> None:
        with self._session_factory() as session:
            session.add(
                AgentStepRow(
                    id=step["id"],
                    agent_run_id=step["agent_run_id"],
                    step_number=step["step_number"],
                    tool=step["tool"],
                    arguments=step.get("arguments", {}),
                    result=step.get("result", ""),
                    evidence_ids=step.get("evidence_ids", []),
                    rag_chunk_ids=step.get("rag_chunk_ids", []),
                    guardrail_decisions=step.get("guardrail_decisions", []),
                    reasoning_summary=step.get("reasoning_summary", ""),
                    tokens=step.get("tokens", 0),
                    created_at=step.get("created_at", datetime.now(UTC)),
                )
            )
            session.commit()

    def list_agent_steps(self, agent_run_id: str) -> list[dict[str, Any]]:
        with self._session_factory() as session:
            rows = session.scalars(
                select(AgentStepRow).where(AgentStepRow.agent_run_id == agent_run_id).order_by(AgentStepRow.step_number)
            ).all()
            return [
                {
                    "id": r.id,
                    "agent_run_id": r.agent_run_id,
                    "step": r.step_number,
                    "tool": r.tool,
                    "arguments": r.arguments,
                    "result": r.result,
                    "evidence_ids": r.evidence_ids,
                    "rag_chunk_ids": r.rag_chunk_ids,
                    "guardrails": r.guardrail_decisions,
                    "reasoning_summary": r.reasoning_summary,
                    "tokens": r.tokens,
                }
                for r in rows
            ]

    def save_correction(self, corr: dict[str, Any]) -> None:
        with self._session_factory() as session:
            session.add(
                OperatorCorrectionRow(
                    id=corr["id"],
                    incident_id=corr["incident_id"],
                    run_id=corr.get("run_id"),
                    original_cause=corr.get("original_cause"),
                    corrected_cause=corr["corrected_cause"],
                    evidence_ids=corr.get("evidence_ids", []),
                    actor=corr["actor"],
                    rationale=corr.get("rationale", ""),
                    created_at=datetime.now(UTC),
                )
            )
            session.commit()

    def save_saga_step(self, step: dict[str, Any]) -> None:
        with self._session_factory() as session:
            session.add(
                SagaStepRow(
                    id=step["id"],
                    incident_id=step["incident_id"],
                    plan_id=step["plan_id"],
                    step_order=step["step_order"],
                    action=step["action"],
                    status=step["status"],
                    details=step.get("details", {}),
                    created_at=datetime.now(UTC),
                )
            )
            session.commit()

    def list_saga_steps(self, incident_id: str) -> list[dict[str, Any]]:
        with self._session_factory() as session:
            rows = session.scalars(
                select(SagaStepRow).where(SagaStepRow.incident_id == incident_id).order_by(SagaStepRow.step_order)
            ).all()
            return [
                {
                    "id": r.id,
                    "plan_id": r.plan_id,
                    "step_order": r.step_order,
                    "action": r.action,
                    "status": r.status,
                    "details": r.details,
                }
                for r in rows
            ]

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
            row = session.scalars(select(WorkerHeartbeatRow).order_by(WorkerHeartbeatRow.last_seen.desc())).first()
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
            stmt = select(OutboxEventRow).where(OutboxEventRow.status == "PENDING").order_by(OutboxEventRow.created_at).limit(limit)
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
            count = session.scalar(
                select(func.count()).select_from(OutboxEventRow).where(OutboxEventRow.status == "PENDING")
            )
            return int(count or 0)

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

    def list_incidents_page(
        self,
        *,
        severity: str | None = None,
        status: str | None = None,
        service: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> dict[str, Any]:
        filters: list[Any] = []
        if status:
            filters.append(IncidentRow.status == status)
        if severity:
            if severity == "SEV-3":
                filters.append(or_(IncidentRow.severity == "SEV-3", IncidentRow.severity == Severity.UNATTRIBUTED.value))
            else:
                filters.append(IncidentRow.severity == severity)
        has_sim_expr = select(SimulationRunRow.id).where(SimulationRunRow.incident_id == IncidentRow.id).exists().label("has_sim")
        with self._session_factory() as session:
            if service is None:
                total_expr = func.count().over().label("total_count")
                stmt = (
                    select(IncidentRow, has_sim_expr, total_expr)
                    .where(*filters)
                    .order_by(IncidentRow.id)
                    .offset((page - 1) * page_size)
                    .limit(page_size)
                )
                rows = session.execute(stmt).all()
                if rows:
                    total = int(rows[0].total_count)
                elif page > 1:
                    total = int(session.scalar(select(func.count()).select_from(IncidentRow).where(*filters)) or 0)
                else:
                    total = 0
                items = [(self._to_incident(r[0]), r[0].version, bool(r[1])) for r in rows]
                return {"items": items, "total": total}
            stmt = select(IncidentRow, has_sim_expr).where(*filters).order_by(IncidentRow.id)
            rows = session.execute(stmt).all()
            matched = [
                (self._to_incident(r[0]), r[0].version, bool(r[1]))
                for r in rows
                if ((r[0].blast_radius[0] if r[0].blast_radius else "payments-api") == service)
            ]
            start = (page - 1) * page_size
            return {"items": matched[start : start + page_size], "total": len(matched)}

    def get_incident_bundle(self, incident_id: str) -> dict[str, Any] | None:
        latest_plan_id = (
            select(RemediationPlanRow.id)
            .where(RemediationPlanRow.incident_id == incident_id)
            .order_by(RemediationPlanRow.version.desc())
            .limit(1)
            .scalar_subquery()
        )
        latest_sim_id = (
            select(SimulationRunRow.id)
            .where(SimulationRunRow.incident_id == incident_id)
            .order_by(SimulationRunRow.created_at.desc())
            .limit(1)
            .scalar_subquery()
        )
        latest_agent_id = (
            select(AgentRunRow.id)
            .where(AgentRunRow.incident_id == incident_id)
            .order_by(AgentRunRow.started_at.desc())
            .limit(1)
            .scalar_subquery()
        )
        latest_ver_id = (
            select(VerificationResultRow.id)
            .where(VerificationResultRow.incident_id == incident_id)
            .order_by(VerificationResultRow.created_at.desc())
            .limit(1)
            .scalar_subquery()
        )
        with self._session_factory() as session:
            row = session.execute(
                select(
                    IncidentRow,
                    PlatformSettingsRow,
                    RemediationPlanRow,
                    VerificationResultRow,
                    latest_sim_id.label("sim_id"),
                    latest_agent_id.label("agent_run_id"),
                )
                .select_from(IncidentRow)
                .outerjoin(PlatformSettingsRow, PlatformSettingsRow.id == "global")
                .outerjoin(RemediationPlanRow, RemediationPlanRow.id == latest_plan_id)
                .outerjoin(VerificationResultRow, VerificationResultRow.id == latest_ver_id)
                .where(IncidentRow.id == incident_id)
            ).first()
            if row is None:
                return None
            inc_row, settings_row, plan_row, ver_row, sim_id, agent_run_id = row
            saga_rows = session.scalars(
                select(SagaStepRow).where(SagaStepRow.incident_id == incident_id).order_by(SagaStepRow.step_order)
            ).all()
            saga_steps = [
                {
                    "id": s.id,
                    "incident_id": s.incident_id,
                    "plan_id": s.plan_id,
                    "step_order": s.step_order,
                    "action": s.action,
                    "status": s.status,
                    "details": s.details,
                }
                for s in saga_rows
            ]
        settings = self._format_settings_row(settings_row) if settings_row is not None else self.get_platform_settings()
        return {
            "incident": self._to_incident(inc_row),
            "version": inc_row.version,
            "settings": settings,
            "has_sim": sim_id is not None,
            "sim_id": sim_id,
            "plan": self._to_plan(plan_row) if plan_row is not None else None,
            "agent_run_id": agent_run_id,
            "saga_steps": saga_steps,
            "verification": self._to_verification(ver_row) if ver_row is not None else None,
        }

    def get_slo_configs(self) -> dict[str, dict[str, Any]]:
        with self._session_factory() as session:
            rows = session.scalars(select(SloConfigRow)).all()
            return {
                r.service_id: {
                    "service_id": r.service_id,
                    "objective": float(r.objective),
                    "version": int(r.version),
                    "updated_by": r.updated_by,
                    "updated_at": (r.updated_at.replace(tzinfo=UTC) if r.updated_at.tzinfo is None else r.updated_at)
                    .astimezone(UTC)
                    .strftime("%Y-%m-%dT%H:%M:%SZ"),
                }
                for r in rows
            }

    def upsert_slo_config(
        self,
        service_id: str,
        *,
        objective: float,
        expected_version: int | None = None,
        actor: str = "sre-operator",
    ) -> dict[str, Any]:
        now = datetime.now(UTC)
        with self._session_factory() as session:
            row = session.get(SloConfigRow, service_id)
            if row is None:
                if expected_version is not None and expected_version != 0:
                    raise ValueError(f"SLO config version conflict for {service_id}: expected {expected_version}, actual 0")
                row = SloConfigRow(
                    service_id=service_id,
                    objective=objective,
                    version=1,
                    updated_by=actor,
                    updated_at=now,
                )
                session.add(row)
            else:
                if expected_version is not None and row.version != expected_version:
                    raise ValueError(
                        f"SLO config version conflict for {service_id}: expected {expected_version}, actual {row.version}"
                    )
                row.objective = objective
                row.version += 1
                row.updated_by = actor
                row.updated_at = now
            session.commit()
            return {
                "service_id": row.service_id,
                "objective": float(row.objective),
                "version": int(row.version),
                "updated_by": row.updated_by,
                "updated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            }

    def get_latest_metric_summary_by_service(self) -> dict[str, dict[str, Any]]:
        with self._session_factory() as session:
            rows = session.scalars(
                select(ObservationRow)
                .where(ObservationRow.kind == "metric", ObservationRow.phase == "pre_action")
                .order_by(ObservationRow.timestamp.desc())
                .limit(200)
            ).all()
            out: dict[str, dict[str, Any]] = {}
            for r in rows:
                if r.service in out:
                    continue
                p = r.payload or {}
                err = float(p.get("value", p.get("error_rate", 0.001)))
                total = int(p.get("total", p.get("denominator_total", 30000)))
                good = int(p.get("good", max(0, round(total * (1.0 - err)))))
                out[r.service] = {
                    "error_rate": max(0.0, min(1.0, err)),
                    "good": good,
                    "total": max(1, total),
                    "rps": float(p.get("rps", 100.0)),
                    "excluded_canary": int(p.get("excluded_canary", 0)),
                    "excluded_rl": int(p.get("excluded_rl", 0)),
                    "excluded_retries": int(p.get("excluded_retries", 0)),
                }
            return out

    def get_slo_snapshot(self) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
        """Fetch SLO overrides and active-incident service telemetry (healthy by default)."""
        configs: dict[str, dict[str, Any]] = {}
        metrics: dict[str, dict[str, Any]] = {}
        active_statuses = (
            IncidentStatus.DETECTED.value,
            IncidentStatus.ATTRIBUTING.value,
            IncidentStatus.ATTRIBUTED.value,
            IncidentStatus.NEEDS_REVIEW.value,
            IncidentStatus.PLANNING.value,
            IncidentStatus.AWAITING_APPROVAL.value,
            IncidentStatus.EXECUTING.value,
            IncidentStatus.VERIFYING.value,
        )
        with self._session_factory() as session:
            for row in session.scalars(select(SloConfigRow)).all():
                configs[row.service_id] = {
                    "service_id": row.service_id,
                    "objective": float(row.objective),
                    "version": int(row.version),
                }

            open_incs = session.scalars(
                select(IncidentRow).where(IncidentRow.status.in_(active_statuses))
            ).all()
            if not open_incs:
                return configs, metrics

            inc_ids = [inc.id for inc in open_incs]
            recovered_ids = set(
                session.scalars(
                    select(VerificationResultRow.incident_id).where(
                        VerificationResultRow.incident_id.in_(inc_ids),
                        VerificationResultRow.recovered.is_(True),
                    )
                ).all()
            )
            sims_by_inc = {
                sim.incident_id: sim.id
                for sim in session.scalars(
                    select(SimulationRunRow).where(SimulationRunRow.incident_id.in_(inc_ids))
                ).all()
            }
            active_run_ids = [sims_by_inc[iid] for iid in inc_ids if iid in sims_by_inc and iid not in recovered_ids]
            sli_by_run: dict[str, dict[str, Any]] = {}
            if active_run_ids:
                sli_rows = session.scalars(
                    select(ObservationRow).where(
                        ObservationRow.run_id.in_(active_run_ids),
                        ObservationRow.kind == "metric",
                        ObservationRow.phase == "pre_action",
                    )
                ).all()
                for ob in sli_rows:
                    p = ob.payload or {}
                    if p.get("name") in {"sli_window_summary", "edge_error_rate"} and ob.run_id:
                        sli_by_run[ob.run_id] = p

            for inc in open_incs:
                if inc.id in recovered_ids:
                    continue
                rid = sims_by_inc.get(inc.id)
                sli_p = sli_by_run.get(rid or "", {})
                if sli_p:
                    err = float(sli_p.get("value", 0.01))
                    total = int(sli_p.get("total", 30000))
                    good = int(sli_p.get("good", max(0, round(total * (1.0 - err)))))
                    rps = float(sli_p.get("rps", 100.0))
                    ex_can = int(sli_p.get("excluded_canary", 0))
                    ex_rl = int(sli_p.get("excluded_rl", 0))
                    ex_ret = int(sli_p.get("excluded_retries", 0))
                else:
                    err = 0.08 if inc.severity == Severity.SEV_1.value else 0.015
                    total = 30000
                    good = round(total * (1.0 - err))
                    rps = 100.0
                    ex_can = ex_rl = ex_ret = 0

                cause_obj = str((inc.attributed_cause or {}).get("object_name", ""))
                cause_note = str((inc.attributed_cause or {}).get("mechanism", "")) or inc.severity
                impacted = list(inc.blast_radius or [])
                if not impacted and cause_obj:
                    impacted = [cause_obj]
                for svc in impacted:
                    prev = metrics.get(svc)
                    if prev is None or err > prev["error_rate"]:
                        metrics[svc] = {
                            "error_rate": max(0.0, min(1.0, err)),
                            "good": good,
                            "total": max(1, total),
                            "rps": rps,
                            "excluded_canary": ex_can,
                            "excluded_rl": ex_rl,
                            "excluded_retries": ex_ret,
                            "incident_id": inc.id,
                            "severity": inc.severity,
                            "note": cause_note,
                        }
        return configs, metrics

    def save_verification_result(self, data: dict[str, Any]) -> None:
        with self._session_factory() as session:
            session.add(
                VerificationResultRow(
                    id=data["id"],
                    incident_id=data["incident_id"],
                    recovered=bool(data["recovered"]),
                    cause_removed=bool(data["cause_removed"]),
                    symptom_resolved=bool(data["symptom_resolved"]),
                    hold_satisfied=bool(data["hold_satisfied"]),
                    metastable_retry_storm=bool(data.get("metastable_retry_storm", False)),
                    proposed_next_step=str(data.get("proposed_next_step", "")),
                    summary=str(data["summary"]),
                    verified_by=str(data.get("verified_by", "verifier")),
                    created_at=data.get("created_at", datetime.now(UTC)),
                )
            )
            session.commit()

    def update_simulation_faults(
        self,
        run_id: str,
        *,
        fault_type: str,
        enabled: bool = True,
        details: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        with self._session_factory() as session:
            row = session.get(SimulationRunRow, run_id)
            if row is None:
                return None
            state = dict(row.controller_state or {})
            faults = dict(state.get("faults") or {})
            faults[fault_type] = {"enabled": enabled, **(details or {})}
            state["faults"] = faults
            if fault_type == "self_heal_conflict":
                state["self_heal_active"] = enabled
            row.controller_state = state
            session.commit()
            return self._to_sim_run(row)

    def get_autonomous_config(self) -> dict[str, Any]:
        default_enabled = os.getenv("AUTONOMOUS_ENABLED", "true").lower() == "true"
        default_mode = os.getenv("SIMULATOR_MODE", "sequential")
        default_interval = float(os.getenv("SIMULATOR_INTERVAL_SECONDS", "60"))
        with self._session_factory() as session:
            row = session.get(AutonomousConfigRow, "global")
            if row is None:
                row = AutonomousConfigRow(
                    id="global",
                    enabled=default_enabled,
                    mode=default_mode if default_mode in {"randomized", "sequential", "scheduled", "manual"} else "sequential",
                    interval_seconds=default_interval,
                    sequential_cursor=0,
                    logical_clock_utc=datetime.now(UTC),
                    last_fault_at=None,
                    cycle_count=0,
                    last_summary="initialized",
                    updated_at=datetime.now(UTC),
                )
                session.add(row)
                session.commit()
            return self._to_auto_config(row)

    def update_autonomous_config(
        self,
        *,
        enabled: bool | None = None,
        mode: str | None = None,
        interval_seconds: float | None = None,
        sequential_cursor: int | None = None,
        logical_clock_utc: datetime | None = None,
        last_fault_at: datetime | None = None,
        cycle_count: int | None = None,
        last_summary: str | None = None,
    ) -> dict[str, Any]:
        with self._session_factory() as session:
            row = session.get(AutonomousConfigRow, "global")
            if row is None:
                self.get_autonomous_config()
                row = session.get(AutonomousConfigRow, "global")
            assert row is not None
            if enabled is not None:
                row.enabled = enabled
            if mode is not None and mode in {"randomized", "sequential", "scheduled", "manual"}:
                row.mode = mode
            if interval_seconds is not None:
                row.interval_seconds = max(1.0, float(interval_seconds))
            if sequential_cursor is not None:
                row.sequential_cursor = int(sequential_cursor)
            if logical_clock_utc is not None:
                row.logical_clock_utc = logical_clock_utc
            if last_fault_at is not None:
                row.last_fault_at = last_fault_at
            if cycle_count is not None:
                row.cycle_count = int(cycle_count)
            if last_summary is not None:
                row.last_summary = last_summary
            row.updated_at = datetime.now(UTC)
            session.commit()
            return self._to_auto_config(row)

    @staticmethod
    def _to_auto_config(row: AutonomousConfigRow) -> dict[str, Any]:
        lclock = row.logical_clock_utc.replace(tzinfo=UTC) if row.logical_clock_utc.tzinfo is None else row.logical_clock_utc
        lf = None
        if row.last_fault_at is not None:
            lf_dt = row.last_fault_at.replace(tzinfo=UTC) if row.last_fault_at.tzinfo is None else row.last_fault_at
            lf = lf_dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        return {
            "enabled": bool(row.enabled),
            "mode": row.mode,
            "interval_seconds": float(row.interval_seconds),
            "sequential_cursor": int(row.sequential_cursor),
            "logical_clock_utc": lclock,
            "logical_clock_iso": lclock.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "last_fault_at": row.last_fault_at.replace(tzinfo=UTC) if (row.last_fault_at and row.last_fault_at.tzinfo is None) else row.last_fault_at,
            "last_fault_at_iso": lf,
            "cycle_count": int(row.cycle_count),
            "last_summary": row.last_summary,
        }

    def list_simulations_by_status(self, statuses: list[str], limit: int = 50) -> list[dict[str, Any]]:
        with self._session_factory() as session:
            rows = session.scalars(
                select(SimulationRunRow)
                .where(SimulationRunRow.status.in_(statuses))
                .order_by(SimulationRunRow.created_at.asc())
                .limit(limit)
            ).all()
            return [self._to_sim_run(r) for r in rows]

    def attach_incident_to_simulation(self, run_id: str, incident_id: str, status: str = "ACTIVE") -> dict[str, Any] | None:
        with self._session_factory() as session:
            row = session.get(SimulationRunRow, run_id)
            if row is None:
                return None
            row.incident_id = incident_id
            row.status = status
            session.commit()
            return self._to_sim_run(row)

    def update_simulation_state(
        self,
        run_id: str,
        *,
        controller_state: dict[str, Any] | None = None,
        phase: str | None = None,
        sim_clock_utc: datetime | None = None,
        status: str | None = None,
    ) -> dict[str, Any] | None:
        with self._session_factory() as session:
            row = session.get(SimulationRunRow, run_id)
            if row is None:
                return None
            if controller_state is not None:
                row.controller_state = controller_state
            if phase is not None:
                row.phase = phase
            if sim_clock_utc is not None:
                row.sim_clock_utc = sim_clock_utc
            if status is not None:
                row.status = status
            session.commit()
            return self._to_sim_run(row)

    def list_incidents_by_statuses(self, statuses: list[IncidentStatus], limit: int = 50) -> list[Incident]:
        values = [s.value for s in statuses]
        with self._session_factory() as session:
            rows = session.scalars(
                select(IncidentRow)
                .where(IncidentRow.status.in_(values))
                .order_by(IncidentRow.id.asc())
                .limit(limit)
            ).all()
            return [self._to_incident(r) for r in rows]

    def get_autonomous_feed(self, limit: int = 10) -> list[dict[str, Any]]:
        with self._session_factory() as session:
            sims = session.scalars(
                select(SimulationRunRow)
                .where(SimulationRunRow.incident_id != "")
                .order_by(SimulationRunRow.created_at.desc())
                .limit(limit)
            ).all()
            feed: list[dict[str, Any]] = []
            for sim in sims:
                inc = session.get(IncidentRow, sim.incident_id)
                if inc is None:
                    continue
                ag = session.scalars(
                    select(AgentRunRow)
                    .where(AgentRunRow.incident_id == inc.id)
                    .order_by(AgentRunRow.started_at.desc())
                ).first()
                plan = session.scalars(
                    select(RemediationPlanRow)
                    .where(RemediationPlanRow.incident_id == inc.id)
                    .order_by(RemediationPlanRow.version.desc())
                ).first()
                saga = session.scalars(
                    select(SagaStepRow)
                    .where(SagaStepRow.incident_id == inc.id)
                    .order_by(SagaStepRow.step_order.desc())
                ).first()
                ver = session.scalars(
                    select(VerificationResultRow)
                    .where(VerificationResultRow.incident_id == inc.id)
                    .order_by(VerificationResultRow.created_at.desc())
                ).first()
                ts = sim.created_at.replace(tzinfo=UTC) if sim.created_at.tzinfo is None else sim.created_at
                feed.append(
                    {
                        "run_id": sim.id,
                        "incident_id": inc.id,
                        "summary": inc.summary,
                        "severity": inc.severity,
                        "status": inc.status,
                        "created_at": ts.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                        "attributed_cause": inc.attributed_cause,
                        "agent_run": {
                            "id": ag.id,
                            "adapter": ag.adapter,
                            "status": ag.status,
                            "steps_used": ag.steps_used,
                            "termination_reason": ag.termination_reason,
                            "injection_flags": list(ag.injection_flags or []),
                        }
                        if ag
                        else None,
                        "plan": {
                            "id": plan.id,
                            "action": (plan.actions[0].get("action") if plan.actions else plan.ladder_level),
                            "target": (plan.actions[0].get("target") if plan.actions else ""),
                            "requires_approval": plan.requires_approval,
                            "approval_state": plan.approval_state,
                            "rationale": plan.rationale,
                        }
                        if plan
                        else None,
                        "action": {
                            "id": saga.id,
                            "action": saga.action,
                            "status": saga.status,
                            "details": saga.details,
                        }
                        if saga
                        else None,
                        "verification": {
                            "recovered": ver.recovered,
                            "cause_removed": ver.cause_removed,
                            "symptom_resolved": ver.symptom_resolved,
                            "summary": ver.summary,
                        }
                        if ver
                        else None,
                    }
                )
            return feed

    @staticmethod
    def _to_verification(row: VerificationResultRow) -> dict[str, Any]:
        ts = row.created_at.replace(tzinfo=UTC) if row.created_at.tzinfo is None else row.created_at
        return {
            "id": row.id,
            "recovered": row.recovered,
            "cause_removed": row.cause_removed,
            "symptom_resolved": row.symptom_resolved,
            "hold_satisfied": row.hold_satisfied,
            "metastable_retry_storm": row.metastable_retry_storm,
            "proposed_next_step": row.proposed_next_step,
            "summary": row.summary,
            "verified_by": row.verified_by,
            "verified_at": ts.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }

    def get_history_page(self, entity_id: str, limit: int = 50) -> tuple[list[HistoryEvent], int, str | None]:
        total_expr = func.count().over().label("total_count")
        stmt = select(HistoryEventRow, total_expr)
        if entity_id != "all":
            stmt = stmt.where(HistoryEventRow.entity_id == entity_id)
        stmt = stmt.order_by(HistoryEventRow.timestamp.desc()).limit(limit + 1)
        with self._session_factory() as session:
            rows = session.execute(stmt).all()
            total_items = int(rows[0].total_count) if rows else 0
            has_next = len(rows) > limit
            next_cursor = rows[limit][0].id if has_next else None
            events = [
                HistoryEvent(
                    id=r[0].id,
                    entity_id=r[0].entity_id,
                    event_type=r[0].event_type,
                    actor=r[0].actor,
                    timestamp=r[0].timestamp,
                    note=r[0].note,
                )
                for r in rows[:limit]
            ]
            return events, total_items, next_cursor

    def get_metrics_counts(self) -> tuple[int, int, int]:
        inc_sq = select(func.count()).select_from(IncidentRow).scalar_subquery()
        runs_sq = select(func.count()).select_from(AgentRunRow).scalar_subquery()
        outbox_sq = (
            select(func.count())
            .select_from(OutboxEventRow)
            .where(OutboxEventRow.status == "PENDING")
            .scalar_subquery()
        )
        with self._session_factory() as session:
            row = session.execute(select(inc_sq, runs_sq, outbox_sq)).one()
            return int(row[0] or 0), int(row[1] or 0), int(row[2] or 0)

    def get_platform_status_snapshot(self, now_utc: datetime | None = None) -> dict[str, Any]:
        now = now_utc or datetime.now(UTC)
        hb_sq = select(WorkerHeartbeatRow.last_seen).order_by(WorkerHeartbeatRow.last_seen.desc()).limit(1).scalar_subquery()
        q_sq = (
            select(func.count())
            .select_from(OutboxEventRow)
            .where(OutboxEventRow.status == "PENDING")
            .scalar_subquery()
        )
        with self._session_factory() as session:
            row = session.execute(
                select(PlatformSettingsRow, hb_sq.label("hb_last_seen"), q_sq.label("queue_depth"))
                .select_from(PlatformSettingsRow)
                .where(PlatformSettingsRow.id == "global")
            ).first()
            if row is None:
                settings = self.get_platform_settings()
                return {
                    "settings": settings,
                    "worker_heartbeat_age_s": self.get_worker_heartbeat_age_s(now),
                    "queue_depth": self.pending_outbox_count(),
                }
            settings_row, hb_last_seen, queue_depth = row
            hb_age: float | None = None
            if hb_last_seen is not None:
                last = hb_last_seen.replace(tzinfo=UTC) if hb_last_seen.tzinfo is None else hb_last_seen
                hb_age = max(0.0, (now - last).total_seconds())
            return {
                "settings": self._format_settings_row(settings_row),
                "worker_heartbeat_age_s": hb_age,
                "queue_depth": int(queue_depth or 0),
            }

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

    @staticmethod
    def _to_plan(row: RemediationPlanRow) -> RemediationPlan:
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

    @staticmethod
    def _to_sim_run(row: SimulationRunRow) -> dict[str, Any]:
        return {
            "id": row.id,
            "seed_incident_id": row.seed_incident_id,
            "incident_id": row.incident_id,
            "scenario_ref": row.scenario_ref,
            "sim_clock_utc": row.sim_clock_utc.replace(tzinfo=UTC)
            if row.sim_clock_utc.tzinfo is None
            else row.sim_clock_utc,
            "phase": row.phase,
            "status": row.status,
            "adapter_mode": row.adapter_mode,
            "controller_state": row.controller_state or {},
        }

    @staticmethod
    def _to_agent_run(row: AgentRunRow) -> dict[str, Any]:
        return {
            "id": row.id,
            "run_id": row.run_id,
            "incident_id": row.incident_id,
            "adapter": row.adapter,
            "status": row.status,
            "steps_used": row.steps_used,
            "max_steps": row.max_steps,
            "tool_calls_used": row.tool_calls_used,
            "max_tool_calls": row.max_tool_calls,
            "tokens_used": row.tokens_used,
            "max_tokens": row.max_tokens,
            "termination_reason": row.termination_reason,
            "injection_flags": list(row.injection_flags or []),
            "started_at": row.started_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "finished_at": row.finished_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if row.finished_at else None,
        }
