from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from cha_bagan.domain.models import HistoryEvent, Incident, IncidentStatus


class InvalidTransitionError(ValueError):
    pass


class ClosureRefusedError(ValueError):
    pass


ALLOWED_TRANSITIONS: dict[IncidentStatus, set[IncidentStatus]] = {
    IncidentStatus.DETECTED: {IncidentStatus.ATTRIBUTING},
    IncidentStatus.ATTRIBUTING: {IncidentStatus.ATTRIBUTED, IncidentStatus.NEEDS_REVIEW},
    IncidentStatus.ATTRIBUTED: {IncidentStatus.PLANNING},
    IncidentStatus.NEEDS_REVIEW: {IncidentStatus.ATTRIBUTING, IncidentStatus.ESCALATED},
    IncidentStatus.PLANNING: {
        IncidentStatus.AWAITING_APPROVAL,
        IncidentStatus.EXECUTING,
        IncidentStatus.ESCALATED,
    },
    IncidentStatus.AWAITING_APPROVAL: {IncidentStatus.EXECUTING, IncidentStatus.NEEDS_REVIEW},
    IncidentStatus.EXECUTING: {IncidentStatus.VERIFYING, IncidentStatus.ESCALATED},
    IncidentStatus.VERIFYING: {
        IncidentStatus.RESOLVED,
        IncidentStatus.PLANNING,
        IncidentStatus.ESCALATED,
    },
    IncidentStatus.ESCALATED: {IncidentStatus.PLANNING},
    IncidentStatus.RESOLVED: {IncidentStatus.ATTRIBUTING},
}


def transition_incident(incident: Incident, target: IncidentStatus) -> IncidentStatus:
    allowed = ALLOWED_TRANSITIONS.get(incident.status, set())
    if target not in allowed:
        raise InvalidTransitionError(
            f"Transition {incident.status.value} -> {target.value} is not valid."
        )
    incident.status = target
    return target


@dataclass(frozen=True)
class ActionOutcome:
    replayed: bool
    result: dict[str, Any]
    history_event: HistoryEvent


def execute_idempotent_action(
    *,
    incident_id: str,
    idempotency_key: str,
    actor: str,
    now_utc: datetime,
    applied_keys: dict[str, dict[str, Any]],
    executor: Callable[[], dict[str, Any]],
    event_id: str,
) -> ActionOutcome:
    """Execute action once per idempotency_key; record action_replayed on duplicate."""
    if idempotency_key in applied_keys:
        return ActionOutcome(
            replayed=True,
            result=applied_keys[idempotency_key],
            history_event=HistoryEvent(
                id=event_id,
                entity_id=incident_id,
                event_type="action_replayed",
                actor=actor,
                timestamp=now_utc,
                note=f"Replayed idempotent action ({idempotency_key}); no side effect applied.",
            ),
        )
    result = executor()
    applied_keys[idempotency_key] = result
    return ActionOutcome(
        replayed=False,
        result=result,
        history_event=HistoryEvent(
            id=event_id,
            entity_id=incident_id,
            event_type="action_executed",
            actor=actor,
            timestamp=now_utc,
            note=f"Executed action ({idempotency_key}).",
        ),
    )


def close_incident(
    *,
    incident: Incident,
    verification_recorded: bool,
    budget_consumed: float,
    actor: str,
    now_utc: datetime,
    event_id: str,
) -> HistoryEvent:
    """Close incident only from VERIFYING with recorded verification."""
    if not verification_recorded:
        raise ClosureRefusedError("Cannot close incident without a recorded verification.")
    transition_incident(incident, IncidentStatus.RESOLVED)
    incident.error_budget_consumed = budget_consumed
    return HistoryEvent(
        id=event_id,
        entity_id=incident.id,
        event_type="incident_resolved",
        actor=actor,
        timestamp=now_utc,
        note=f"Incident closed; error_budget_consumed={budget_consumed:.4f}.",
    )
