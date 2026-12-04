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


def _assert_success_envelope(body: dict, expected_rid: str | None = None) -> None:
    assert body["success"] is True
    assert body["error"] is None
    assert body["meta"]["api_version"] == "v1"
    assert body["meta"]["timestamp"].endswith("Z")
    if expected_rid:
        assert body["meta"]["request_id"] == expected_rid


def test_api_v1_swagger_envelope_and_seed() -> None:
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

    req = _fake_request("req_abc")
    live = _route(app, "/health/live")(req)
    _assert_success_envelope(live, "req_abc")
    assert live["data"] == {"status": "ok"}

    incidents = _route(app, "/api/v1/incidents")(page=1, page_size=20, request=req)
    _assert_success_envelope(incidents, "req_abc")
    assert incidents["meta"]["pagination"]["total_items"] >= 1
    assert incidents["data"][0]["id"] == "INC-001"

    obs = _route(app, "/api/v1/observations")(service=None, kind=None, run_id=None, limit=50, request=req)
    _assert_success_envelope(obs, "req_abc")
    assert len(obs["data"]) >= 1

    revs = _route(app, "/api/v1/revisions")(object_name=None, source=None, limit=50, request=req)
    _assert_success_envelope(revs, "req_abc")
    assert len(revs["data"]) >= 1
    assert seed_from_fixtures(app.state.store) == 0


def test_api_error_envelopes_and_validation_handler() -> None:
    app = create_app("sqlite:///:memory:", seed=False)
    req = _fake_request("req_err")

    with pytest.raises(AppApiError) as exc_info:
        _route(app, "/api/v1/incidents/{incident_id}")("UNKNOWN-999", req)
    resp = app_api_error_handler(req, exc_info.value)  # type: ignore[arg-type]
    assert resp.status_code == 404
    body = json.loads(resp.body)
    assert body["success"] is False
    assert body["data"] is None
    assert body["meta"]["request_id"] == "req_err"
    assert body["error"]["code"] == ErrorCode.INCIDENT_NOT_FOUND.value

    val_exc = RequestValidationError(
        [{"loc": ("query", "page_size"), "msg": "Input should be <= 100", "type": "less_than_equal"}]
    )
    vresp = validation_error_handler(req, val_exc)
    assert vresp.status_code == 422
    vbody = json.loads(vresp.body)
    assert vbody["success"] is False
    assert vbody["error"]["code"] == ErrorCode.VALIDATION_ERROR.value
    assert vbody["error"]["details"][0]["field"] == "query.page_size"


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
    req = _fake_request("req_life")

    patched = _route(app, "/api/v1/incidents/{incident_id}", "PATCH")(
        "INC-002",
        IncidentPatchRequest(severity=Severity.SEV_1, severity_reason="Confirmed page", actor="sre-demo"),
        req,
    )
    _assert_success_envelope(patched, "req_life")
    assert patched["data"]["severity"] == "SEV-1"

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
        req,
    )
    _assert_success_envelope(attr, "req_life")
    assert attr["data"]["status"] == "ATTRIBUTED"

    plan = _route(app, "/api/v1/incidents/{incident_id}/plans", "POST")(
        "INC-002",
        PlanRequest(target="DestinationRule/ledger-service", actor="platform-planner"),
        req,
    )
    _assert_success_envelope(plan, "req_life")
    plan_id = plan["data"]["plan_id"]
    assert plan["data"]["incident_status"] == "AWAITING_APPROVAL"

    approved = _route(app, "/api/v1/incidents/{incident_id}/approvals", "POST")(
        "INC-002",
        ApprovalRequest(plan_id=plan_id, decision="approve", actor="sre-demo"),
        req,
    )
    _assert_success_envelope(approved, "req_life")
    assert approved["data"]["incident_status"] == "EXECUTING"

    executed = _route(app, "/api/v1/incidents/{incident_id}/actions", "POST")(
        "INC-002",
        ActionRequest(action="roll_back", target="DestinationRule/ledger-service", actor="sre-demo", idempotency_key="k-life-1", plan_id=plan_id),
        req,
    )
    _assert_success_envelope(executed, "req_life")
    assert executed["data"]["replayed"] is False

    verified = _route(app, "/api/v1/incidents/{incident_id}/verification", "POST")(
        "INC-002",
        VerificationRequest(actor="slo-verifier", hold_seconds=300),
        req,
    )
    _assert_success_envelope(verified, "req_life")
    assert verified["data"]["recovered"] is True

    closed = _route(app, "/api/v1/incidents/{incident_id}/closure", "POST")(
        "INC-002",
        ClosureRequest(actor="sre-demo", budget_consumed=0.0164),
        req,
    )
    _assert_success_envelope(closed, "req_life")
    assert closed["data"]["status"] == "RESOLVED"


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
    req = _fake_request("req_sh")
    with pytest.raises(AppApiError) as exc:
        _route(app, "/api/v1/incidents/{incident_id}/actions", "POST")(
            "INC-003",
            ActionRequest(action="roll_back", target="DestinationRule/ledger-service", actor="auto-agent", idempotency_key="k-sh", self_heal_active=True),
            req,
        )
    assert exc.value.code == ErrorCode.SAFETY_CHECK_FAILED
