from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from cha_bagan.adapters.db import SqlAlchemyAuditStore
from cha_bagan.domain.lifecycle import (
    ClosureRefusedError,
    InvalidTransitionError,
    close_incident,
    execute_idempotent_action,
    transition_incident,
)
from cha_bagan.domain.models import IncidentStatus

CONFIG_PATH = Path(__file__).resolve().parents[3] / "config" / "slo.yaml"


def _error_response(status_code: int, code: str, message: str, detail: str) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"error": code, "message": message, "detail": detail},
    )


class ActionRequest(BaseModel):
    action: str
    target: str
    actor: str
    idempotency_key: str
    approved: bool = False


class ClosureRequest(BaseModel):
    actor: str
    budget_consumed: float = 0.0


def create_app(database_url: str | None = None) -> FastAPI:
    db_url = database_url or os.getenv("DATABASE_URL", "sqlite:///./cha_bagan.db")
    store = SqlAlchemyAuditStore(db_url)
    app = FastAPI(title="CHA-BAGAN OPS AI", version="0.1.0")
    app.state.store = store

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/ready")
    def ready() -> dict[str, str]:
        return {"status": "ready"}

    @app.get("/slo")
    def get_slo() -> dict[str, Any]:
        return yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))

    @app.get("/incidents")
    def list_incidents() -> list[dict[str, Any]]:
        return [
            {
                "id": i.id,
                "summary": i.summary,
                "severity": i.severity.value,
                "status": i.status.value,
                "error_budget_consumed": i.error_budget_consumed,
            }
            for i in store.list_incidents()
        ]

    @app.get("/incidents/{incident_id}")
    def get_incident(incident_id: str) -> Any:
        inc = store.get_incident(incident_id)
        if inc is None:
            return _error_response(
                404, "INCIDENT_NOT_FOUND", f"Unknown incident: {incident_id}", "Check the incident ID."
            )
        return {
            "id": inc.id,
            "summary": inc.summary,
            "severity": inc.severity.value,
            "severity_reason": inc.severity_reason,
            "status": inc.status.value,
            "attributed_cause": inc.attributed_cause,
            "blast_radius": inc.blast_radius,
            "error_budget_consumed": inc.error_budget_consumed,
            "error_budget_remaining": inc.error_budget_remaining,
        }

    @app.get("/history/{entity_id}")
    def get_history(entity_id: str) -> list[dict[str, Any]]:
        return [
            {
                "id": e.id,
                "entity_id": e.entity_id,
                "event_type": e.event_type,
                "actor": e.actor,
                "timestamp": e.timestamp.isoformat(),
                "note": e.note,
            }
            for e in store.get_history(entity_id)
        ]

    @app.post("/incidents/{incident_id}/actions")
    def execute_action(incident_id: str, body: ActionRequest) -> Any:
        inc = store.get_incident(incident_id)
        if inc is None:
            return _error_response(
                404, "INCIDENT_NOT_FOUND", f"Unknown incident: {incident_id}", "Check the incident ID."
            )

        existing = store.get_idempotency_result(body.idempotency_key)
        applied: dict[str, dict[str, Any]] = {}
        if existing is not None:
            applied[body.idempotency_key] = existing
            outcome = execute_idempotent_action(
                incident_id=incident_id,
                idempotency_key=body.idempotency_key,
                actor=body.actor,
                now_utc=datetime.now(timezone.utc),
                applied_keys=applied,
                executor=lambda: {},
                event_id=f"EVT-{uuid.uuid4().hex[:8]}",
            )
            store.append_history(outcome.history_event)
            return {"replayed": True, "result": outcome.result}

        if not body.approved:
            return _error_response(
                409,
                "APPROVAL_REQUIRED",
                "Action requires human approval that has not been granted.",
                "Obtain approval from an SRE or platform engineer before executing.",
            )

        if inc.status not in {IncidentStatus.AWAITING_APPROVAL, IncidentStatus.PLANNING, IncidentStatus.EXECUTING}:
            return _error_response(
                409,
                "INVALID_TRANSITION",
                f"Cannot execute action from status {inc.status.value}.",
                "Incident must be in PLANNING, AWAITING_APPROVAL, or EXECUTING.",
            )

        outcome = execute_idempotent_action(
            incident_id=incident_id,
            idempotency_key=body.idempotency_key,
            actor=body.actor,
            now_utc=datetime.now(timezone.utc),
            applied_keys=applied,
            executor=lambda: {"action": body.action, "target": body.target, "status": "applied"},
            event_id=f"EVT-{uuid.uuid4().hex[:8]}",
        )
        store.save_idempotency_result(body.idempotency_key, outcome.result)
        store.append_history(outcome.history_event)
        transition_incident(inc, IncidentStatus.VERIFYING)
        store.save_incident(inc)
        return {"replayed": False, "result": outcome.result}

    @app.post("/incidents/{incident_id}/closure")
    def close(incident_id: str, body: ClosureRequest) -> Any:
        inc = store.get_incident(incident_id)
        if inc is None:
            return _error_response(
                404, "INCIDENT_NOT_FOUND", f"Unknown incident: {incident_id}", "Check the incident ID."
            )
        history = store.get_history(incident_id)
        verified = any(e.event_type == "recovery_verified" for e in history)
        try:
            evt = close_incident(
                incident=inc,
                verification_recorded=verified,
                budget_consumed=body.budget_consumed,
                actor=body.actor,
                now_utc=datetime.now(timezone.utc),
                event_id=f"EVT-{uuid.uuid4().hex[:8]}",
            )
        except (ClosureRefusedError, InvalidTransitionError) as exc:
            return _error_response(409, "CLOSURE_REFUSED", str(exc), "Record recovery_verified first.")
        store.save_incident(inc)
        store.append_history(evt)
        return {"status": inc.status.value, "error_budget_consumed": inc.error_budget_consumed}

    return app


app = create_app()
