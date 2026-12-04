from __future__ import annotations

import json
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from fastapi.exceptions import RequestValidationError

from cha_bagan.adapters.api import (
    ActionRequest,
    ApprovalRequest,
    AttributionRequest,
    ClosureRequest,
    IncidentPatchRequest,
    PlanRequest,
    VerificationRequest,
    app_api_error_handler,
    create_app,
    validation_error_handler,
)
from cha_bagan.adapters.api_schemas import AppApiError, ErrorCode
from cha_bagan.adapters.seed import seed_from_fixtures
from cha_bagan.domain.models import Incident, IncidentStatus, Severity


def _iter_routes(routes):
    for r in routes:
        if hasattr(r, "original_router"):
            yield from _iter_routes(r.original_router.routes)
        elif hasattr(r, "routes"):
            yield from _iter_routes(r.routes)
        else:
            yield getattr(r, "path", None) or "", r


def _route(app, path: str, method: str = "GET"):
    for full_path, r in _iter_routes(app.routes):
        if full_path == path and method in getattr(r, "methods", set()):
            return r.endpoint
    raise AssertionError(f"Route {method} {path} not found")


def _fake_request(rid: str = "req_test123"):
    return SimpleNamespace(state=SimpleNamespace(request_id=rid))


def test_api_v1_frontend_contract_and_seed() -> None:
    app = create_app("sqlite:///:memory:", seed=True)
    schema = app.openapi()
    assert schema["info"]["title"] == "CHA-BAGAN OPS AI"
    for path in (
        "/health/live",
        "/health/ready",
        "/metrics",
        "/api/v1/services",
        "/api/v1/slo",
        "/api/v1/topology",
        "/api/v1/observations",
        "/api/v1/revisions",
        "/api/v1/incidents",
        "/api/v1/incidents/{incident_id}",
        "/api/v1/incidents/{incident_id}/attribution",
        "/api/v1/incidents/{incident_id}/plans",
        "/api/v1/incidents/{incident_id}/approvals",
        "/api/v1/incidents/{incident_id}/actions",
        "/api/v1/incidents/{incident_id}/verification",
        "/api/v1/incidents/{incident_id}/closure",
        "/api/v1/approvals",
        "/api/v1/agent/runs",
        "/api/v1/scenarios",
        "/api/v1/scenarios/{scenario_id}/runs",
        "/api/v1/history/{entity_id}",
    ):
        assert path in schema["paths"]

    assert _route(app, "/health/live")() == {"status": "ok"}

    incidents = _route(app, "/api/v1/incidents")(page=1, page_size=20)
    assert incidents["total"] >= 1
    assert incidents["items"][0]["id"] == "INC-001"
    assert incidents["source"] in {"fixture", "live"}

    obs = _route(app, "/api/v1/observations")(service=None, kind=None, run_id=None, limit=50)
    assert len(obs["items"]) >= 1
    revs = _route(app, "/api/v1/revisions")(object_name=None, source=None, limit=50)
    assert len(revs["items"]) >= 1
    assert seed_from_fixtures(app.state.store) == 0


def test_api_error_bodies_and_validation_handler() -> None:
    app = create_app("sqlite:///:memory:", seed=False)
    req = _fake_request("req_err")

    with pytest.raises(AppApiError) as exc_info:
        _route(app, "/api/v1/incidents/{incident_id}")("UNKNOWN-999")
    resp = app_api_error_handler(req, exc_info.value)  # type: ignore[arg-type]
    assert resp.status_code == 404
    body = json.loads(resp.body)
    assert body["error"] == ErrorCode.INCIDENT_NOT_FOUND.value
    assert "UNKNOWN-999" in body["message"]
    assert resp.headers["X-Request-Id"] == "req_err"

    val_exc = RequestValidationError(
        [{"loc": ("query", "page_size"), "msg": "Input should be <= 100", "type": "less_than_equal"}]
    )
    vresp = validation_error_handler(req, val_exc)
    assert vresp.status_code == 422
    vbody = json.loads(vresp.body)
    assert vbody["error"] == ErrorCode.VALIDATION_ERROR.value
    assert "query.page_size" in vbody["fields"]


def test_api_full_lifecycle_through_closure() -> None:
    app = create_app("sqlite:///:memory:", seed=False)
    app.state.store.save_incident(
        Incident(
            id="INC-002",
            summary="Pool collapse",
            severity=Severity.SEV_1,
            severity_reason="142x burn",
            status=IncidentStatus.DETECTED,
            blast_radius=["payments-api"],
        )
    )
    app.state.store.save_observation(
        "POST-OBS-002",
        "metric",
        "gateway-edge",
        datetime.now(UTC),
        {"evidence_id": "POST-OBS-002", "name": "edge_error_rate", "value": 0.0005, "cause_removed": True},
        phase="post_action",
    )

    patched = _route(app, "/api/v1/incidents/{incident_id}", "PATCH")(
        "INC-002",
        IncidentPatchRequest(severity=Severity.SEV_1, severity_reason="Confirmed page", actor="sre-demo"),
    )
    assert patched["severity"] == "SEV-1"

    attr = _route(app, "/api/v1/incidents/{incident_id}/attribution", "POST")(
        "INC-002",
        AttributionRequest(
            decision="confirm",
            object_kind="DestinationRule",
            object_name="ledger-service",
            field="trafficPolicy.connectionPool.tcp.maxConnections",
            previous_value="200",
            current_value="20",
            change_event="a41f9c2",
            ruled_out=["pod_crash: all ready"],
            actor="sre-demo",
        ),
    )
    assert attr["status"] == "ATTRIBUTED"

    plan = _route(app, "/api/v1/incidents/{incident_id}/plans", "POST")(
        "INC-002",
        PlanRequest(target="DestinationRule/ledger-service", actor="platform-planner"),
    )
    plan_id = plan["plan_id"]
    assert plan["incident_status"] == "AWAITING_APPROVAL"

    approved = _route(app, "/api/v1/incidents/{incident_id}/approvals", "POST")(
        "INC-002",
        ApprovalRequest(plan_id=plan_id, decision="approve", actor="sre-demo"),
    )
    assert approved["incident_status"] == "EXECUTING"

    executed = _route(app, "/api/v1/incidents/{incident_id}/actions", "POST")(
        "INC-002",
        ActionRequest(action="roll_back", target="DestinationRule/ledger-service", actor="sre-demo", idempotency_key="k-life-1", plan_id=plan_id),
    )
    assert executed["replayed"] is False

    verified = _route(app, "/api/v1/incidents/{incident_id}/verification", "POST")(
        "INC-002",
        VerificationRequest(actor="slo-verifier", hold_seconds=300),
    )
    assert verified["recovered"] is True

    closed = _route(app, "/api/v1/incidents/{incident_id}/closure", "POST")(
        "INC-002",
        ClosureRequest(actor="sre-demo", budget_consumed=0.0164),
    )
    assert closed["status"] == "RESOLVED"


def test_api_self_heal_safety_refusal() -> None:
    app = create_app("sqlite:///:memory:", seed=False)
    app.state.store.save_incident(
        Incident(
            id="INC-003",
            summary="Self-heal conflict",
            severity=Severity.SEV_1,
            severity_reason="142x burn",
            status=IncidentStatus.AWAITING_APPROVAL,
        )
    )
    with pytest.raises(AppApiError) as exc:
        _route(app, "/api/v1/incidents/{incident_id}/actions", "POST")(
            "INC-003",
            ActionRequest(action="roll_back", target="DestinationRule/ledger-service", actor="auto-agent", idempotency_key="k-sh", self_heal_active=True),
        )
    assert exc.value.code == ErrorCode.SAFETY_CHECK_FAILED
