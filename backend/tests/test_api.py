from __future__ import annotations

import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi.exceptions import RequestValidationError

from cha_bagan.adapters.api import (
    ActionRequest,
    ClosureRequest,
    app_api_error_handler,
    create_app,
    validation_error_handler,
)
from cha_bagan.adapters.api_schemas import AppApiError, ErrorCode
from cha_bagan.adapters.seed import seed_from_fixtures
from cha_bagan.domain.models import HistoryEvent, Incident, IncidentStatus, Severity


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
        "/api/v1/incidents",
        "/api/v1/incidents/{incident_id}",
        "/api/v1/incidents/{incident_id}/actions",
        "/api/v1/incidents/{incident_id}/closure",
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
    # Seed is idempotent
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
    assert body["error"]["code"] == ErrorCode.RESOURCE_NOT_FOUND.value

    val_exc = RequestValidationError(
        [{"loc": ("query", "page_size"), "msg": "Input should be <= 100", "type": "less_than_equal"}]
    )
    vresp = validation_error_handler(req, val_exc)
    assert vresp.status_code == 422
    vbody = json.loads(vresp.body)
    assert vbody["error"]["code"] == ErrorCode.VALIDATION_ERROR.value
    assert vbody["error"]["details"][0]["field"] == "query.page_size"


def test_api_action_approval_replay_and_closure() -> None:
    app = create_app("sqlite:///:memory:", seed=False)
    app.state.store.save_incident(
        Incident(
            id="INC-001",
            summary="Pool collapse",
            severity=Severity.SEV_1,
            severity_reason="142x burn",
            status=IncidentStatus.AWAITING_APPROVAL,
        )
    )
    req = _fake_request("req_act")
    exec_ep = _route(app, "/api/v1/incidents/{incident_id}/actions", "POST")
    close_ep = _route(app, "/api/v1/incidents/{incident_id}/closure", "POST")
    history_ep = _route(app, "/api/v1/history/{entity_id}", "GET")

    with pytest.raises(AppApiError) as unapproved:
        exec_ep(
            "INC-001",
            ActionRequest(
                action="roll_back",
                target="DestinationRule/ledger-service",
                actor="auto-agent",
                idempotency_key="k-1",
                approved=False,
            ),
            req,
        )
    assert unapproved.value.code == ErrorCode.APPROVAL_REQUIRED

    first = exec_ep(
        "INC-001",
        ActionRequest(
            action="roll_back",
            target="DestinationRule/ledger-service",
            actor="sre-demo",
            idempotency_key="k-1",
            approved=True,
        ),
        req,
    )
    _assert_success_envelope(first, "req_act")
    assert first["data"]["replayed"] is False

    replay = exec_ep(
        "INC-001",
        ActionRequest(
            action="roll_back",
            target="DestinationRule/ledger-service",
            actor="sre-demo",
            idempotency_key="k-1",
            approved=True,
        ),
        req,
    )
    _assert_success_envelope(replay, "req_act")
    assert replay["data"]["replayed"] is True

    with pytest.raises(AppApiError) as refused:
        close_ep("INC-001", ClosureRequest(actor="sre-demo", budget_consumed=0.0164), req)
    assert refused.value.code == ErrorCode.VERIFICATION_FAILED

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
    closed = close_ep("INC-001", ClosureRequest(actor="sre-demo", budget_consumed=0.0164), req)
    _assert_success_envelope(closed, "req_act")
    assert closed["data"]["status"] == "RESOLVED"

    history = history_ep("INC-001", limit=50, request=req)
    _assert_success_envelope(history, "req_act")
    assert [h["event_type"] for h in history["data"]] == [
        "action_executed",
        "action_replayed",
        "recovery_verified",
        "incident_resolved",
    ]
