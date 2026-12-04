from __future__ import annotations

import json
from datetime import datetime, timezone

from cha_bagan.adapters.api import ActionRequest, ClosureRequest, create_app
from cha_bagan.domain.models import HistoryEvent, Incident, IncidentStatus, Severity


def _route(app, path: str, method: str = "GET"):
    for r in app.routes:
        if getattr(r, "path", None) == path and method in getattr(r, "methods", set()):
            return r.endpoint
    raise AssertionError(f"Route {method} {path} not found")


def test_api_swagger_openapi_and_config_routes() -> None:
    app = create_app("sqlite:///:memory:")
    schema = app.openapi()
    assert schema["info"]["title"] == "CHA-BAGAN OPS AI"
    for path in (
        "/health",
        "/ready",
        "/services",
        "/slo",
        "/incidents",
        "/incidents/{incident_id}",
        "/incidents/{incident_id}/actions",
        "/incidents/{incident_id}/closure",
        "/history/{entity_id}",
    ):
        assert path in schema["paths"]

    assert _route(app, "/health")() == {"status": "ok"}
    assert _route(app, "/ready")() == {"status": "ready"}
    assert "payments-api" in _route(app, "/services")()["edge_path_services"]
    assert _route(app, "/slo")()["slo"]["default_objective"] == 0.999

    res_404 = _route(app, "/incidents/{incident_id}")("UNKNOWN-999")
    assert res_404.status_code == 404
    assert json.loads(res_404.body)["error"] == "INCIDENT_NOT_FOUND"


def test_api_action_approval_replay_and_closure() -> None:
    app = create_app("sqlite:///:memory:")
    app.state.store.save_incident(
        Incident(
            id="INC-001",
            summary="Pool collapse",
            severity=Severity.SEV_1,
            severity_reason="142x burn",
            status=IncidentStatus.AWAITING_APPROVAL,
        )
    )
    exec_ep = _route(app, "/incidents/{incident_id}/actions", "POST")
    close_ep = _route(app, "/incidents/{incident_id}/closure", "POST")
    history_ep = _route(app, "/history/{entity_id}", "GET")

    unapproved = exec_ep(
        "INC-001",
        ActionRequest(
            action="roll_back",
            target="DestinationRule/ledger-service",
            actor="auto-agent",
            idempotency_key="k-1",
            approved=False,
        ),
    )
    assert unapproved.status_code == 409
    assert json.loads(unapproved.body)["error"] == "APPROVAL_REQUIRED"

    first = exec_ep(
        "INC-001",
        ActionRequest(
            action="roll_back",
            target="DestinationRule/ledger-service",
            actor="sre-demo",
            idempotency_key="k-1",
            approved=True,
        ),
    )
    assert first["replayed"] is False

    replay = exec_ep(
        "INC-001",
        ActionRequest(
            action="roll_back",
            target="DestinationRule/ledger-service",
            actor="sre-demo",
            idempotency_key="k-1",
            approved=True,
        ),
    )
    assert replay["replayed"] is True

    # Closure refused without recovery_verified
    refused = close_ep("INC-001", ClosureRequest(actor="sre-demo", budget_consumed=0.0164))
    assert refused.status_code == 409
    assert json.loads(refused.body)["error"] == "CLOSURE_REFUSED"

    # Record verification, then close
    app.state.store.append_history(
        HistoryEvent(
            id="EVT-VER",
            entity_id="INC-001",
            event_type="recovery_verified",
            actor="verifier",
            timestamp=datetime.now(timezone.utc),
            note="Indicator recovered to 99.95%.",
        )
    )
    closed = close_ep("INC-001", ClosureRequest(actor="sre-demo", budget_consumed=0.0164))
    assert closed["status"] == "RESOLVED"

    history = history_ep("INC-001")
    assert [h["event_type"] for h in history] == [
        "action_executed",
        "action_replayed",
        "recovery_verified",
        "incident_resolved",
    ]
