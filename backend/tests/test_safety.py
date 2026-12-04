from __future__ import annotations

from datetime import datetime, timedelta, timezone

from cha_bagan.domain.models import AutonomyLevel, ConfigRevision, IdempotencyClass
from cha_bagan.domain.safety import SafetyContext, evaluate_safety_chain


def _rev(minutes_ago: int, message: str = "fix: pool", is_emergency: bool = False) -> ConfigRevision:
    now = datetime(2026, 12, 3, 2, 30, 0, tzinfo=timezone.utc)
    return ConfigRevision(
        id="CFG-1",
        repository="infra/mesh",
        path="destinationrules/ledger-service.yaml",
        object_kind="DestinationRule",
        object_name="ledger-service",
        field_name="maxConnections",
        previous_value="200",
        current_value="20",
        commit_sha="a41f9c2",
        author="farhana@kolapata.example",
        committed_at=now - timedelta(minutes=minutes_ago),
        message=message,
        is_emergency=is_emergency,
    )


def test_human_recency_blocks_auto_revert() -> None:
    now = datetime(2026, 12, 3, 2, 30, 0, tzinfo=timezone.utc)
    ctx = SafetyContext(
        now_utc=now,
        revision=_rev(22),
        self_heal_active=False,
        in_sync_window=False,
        idempotency_class=IdempotencyClass.IDEMPOTENT,
        reversible=True,
        blast_radius_services=["payments-api"],
        autonomy_level=AutonomyLevel.L3,
        human_approved=False,
    )
    res = evaluate_safety_chain(ctx)
    assert res.allowed is False
    assert res.blocking_guard == "human_recency"


def test_self_heal_escalates() -> None:
    now = datetime(2026, 12, 3, 2, 30, 0, tzinfo=timezone.utc)
    ctx = SafetyContext(
        now_utc=now,
        revision=_rev(60),
        self_heal_active=True,
        in_sync_window=False,
        idempotency_class=IdempotencyClass.IDEMPOTENT,
        reversible=True,
        blast_radius_services=["payments-api"],
        autonomy_level=AutonomyLevel.L3,
        human_approved=True,
    )
    res = evaluate_safety_chain(ctx)
    assert res.allowed is False
    assert res.escalate is True
    assert res.blocking_guard == "self_heal_ownership"


def test_l3_idempotent_reversible_allowed() -> None:
    now = datetime(2026, 12, 3, 2, 30, 0, tzinfo=timezone.utc)
    ctx = SafetyContext(
        now_utc=now,
        revision=_rev(60),
        self_heal_active=False,
        in_sync_window=False,
        idempotency_class=IdempotencyClass.IDEMPOTENT,
        reversible=True,
        blast_radius_services=["payments-api"],
        autonomy_level=AutonomyLevel.L3,
        human_approved=False,
    )
    res = evaluate_safety_chain(ctx)
    assert res.allowed is True
