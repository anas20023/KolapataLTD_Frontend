from __future__ import annotations

from fastapi.testclient import TestClient

from cha_bagan.adapters.api import create_app
from cha_bagan.domain.models import Incident, IncidentStatus, Severity


def test_api_health_and_404() -> None:
    app = create_app("sqlite:///:memory:")
    client = TestClient(app)
    assert client.get("/health").status_code == 200
    assert client.get("/ready").status_code == 200
    res = client.get("/incidents/UNKNOWN-999")
    assert res.status_code == 404
    assert res.json()["error"] == "INCIDENT_NOT_FOUND"


def test_api_action_approval_and_idempotent_replay() -> None:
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
    client = TestClient(app)

    unapproved = client.post(
        "/incidents/INC-001/actions",
        json={
            "action": "roll_back",
            "target": "DestinationRule/ledger-service",
            "actor": "auto-agent",
            "idempotency_key": "k-1",
            "approved": False,
        },
    )
    assert unapproved.status_code == 409
    assert unapproved.json()["error"] == "APPROVAL_REQUIRED"

    first = client.post(
        "/incidents/INC-001/actions",
        json={
            "action": "roll_back",
            "target": "DestinationRule/ledger-service",
            "actor": "sre-demo",
            "idempotency_key": "k-1",
            "approved": True,
        },
    )
    assert first.status_code == 200
    assert first.json()["replayed"] is False

    replay = client.post(
        "/incidents/INC-001/actions",
        json={
            "action": "roll_back",
            "target": "DestinationRule/ledger-service",
            "actor": "sre-demo",
            "idempotency_key": "k-1",
            "approved": True,
        },
    )
    assert replay.status_code == 200
    assert replay.json()["replayed"] is True

    history = client.get("/history/INC-001").json()
    assert [h["event_type"] for h in history] == ["action_executed", "action_replayed"]
