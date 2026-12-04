from __future__ import annotations

from datetime import datetime, timezone

import pytest

from cha_bagan.domain.lifecycle import (
    ClosureRefusedError,
    InvalidTransitionError,
    close_incident,
    execute_idempotent_action,
    transition_incident,
)
from cha_bagan.domain.models import Incident, IncidentStatus, Severity


def _incident(status: IncidentStatus = IncidentStatus.DETECTED) -> Incident:
    return Incident(
        id="INC-001",
        summary="Pool collapse",
        severity=Severity.SEV_1,
        severity_reason="142x burn",
        status=status,
    )


def test_invalid_transition_raises() -> None:
    inc = _incident(IncidentStatus.DETECTED)
    with pytest.raises(InvalidTransitionError):
        transition_incident(inc, IncidentStatus.RESOLVED)


def test_close_refused_without_verification() -> None:
    inc = _incident(IncidentStatus.VERIFYING)
    with pytest.raises(ClosureRefusedError):
        close_incident(
            incident=inc,
            verification_recorded=False,
            budget_consumed=0.0164,
            actor="sre-demo",
            now_utc=datetime(2026, 12, 3, 2, 10, 0, tzinfo=timezone.utc),
            event_id="EVT-1",
        )


def test_duplicate_idempotency_key_one_effect_two_records() -> None:
    calls = 0
    applied: dict[str, dict[str, str]] = {}

    def _run() -> dict[str, str]:
        nonlocal calls
        calls += 1
        return {"status": "rolled_back"}

    now = datetime(2026, 12, 3, 2, 10, 0, tzinfo=timezone.utc)
    first = execute_idempotent_action(
        incident_id="INC-001",
        idempotency_key="key-1",
        actor="sre-demo",
        now_utc=now,
        applied_keys=applied,
        executor=_run,
        event_id="EVT-1",
    )
    second = execute_idempotent_action(
        incident_id="INC-001",
        idempotency_key="key-1",
        actor="sre-demo",
        now_utc=now,
        applied_keys=applied,
        executor=_run,
        event_id="EVT-2",
    )
    assert calls == 1
    assert first.replayed is False
    assert first.history_event.event_type == "action_executed"
    assert second.replayed is True
    assert second.history_event.event_type == "action_replayed"
