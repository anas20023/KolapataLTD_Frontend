from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from cha_bagan.domain.models import AutonomyLevel, ConfigRevision, IdempotencyClass


class LadderLevel(StrEnum):
    RETRY_WITH_BACKOFF = "retry_with_backoff"
    REFRESH = "refresh"
    CIRCUIT_BREAK = "circuit_break"
    FALL_BACK = "fall_back"
    ROLL_BACK = "roll_back"
    QUARANTINE = "quarantine"
    ESCALATE_TO_HUMAN = "escalate_to_human"


@dataclass(frozen=True)
class SafetyContext:
    now_utc: datetime
    revision: ConfigRevision | None
    self_heal_active: bool
    in_sync_window: bool
    idempotency_class: IdempotencyClass
    reversible: bool
    blast_radius_services: list[str]
    autonomy_level: AutonomyLevel
    human_approved: bool
    human_recency_minutes: int = 30
    emergency_prefix: str = "EMERGENCY-"


@dataclass(frozen=True)
class SafetyDecision:
    allowed: bool
    requires_approval: bool
    escalate: bool
    blocking_guard: str | None = None
    reason: str = ""


def evaluate_safety_chain(ctx: SafetyContext) -> SafetyDecision:
    """Evaluate safety gates in order: kill_switch_l0 > human_recency > emergency > self_heal > sync_window > idempotency > blast_radius > autonomy_level > approval."""
    if ctx.autonomy_level == AutonomyLevel.L0:
        return SafetyDecision(
            allowed=False,
            requires_approval=False,
            escalate=True,
            blocking_guard="kill_switch_l0",
            reason="Autonomy level L0 (observe-only / kill switch) refuses remediation actions.",
        )

    if ctx.revision is not None:
        age = ctx.now_utc - ctx.revision.committed_at
        if age < timedelta(minutes=ctx.human_recency_minutes):
            return SafetyDecision(
                allowed=False,
                requires_approval=True,
                escalate=False,
                blocking_guard="human_recency",
                reason=f"Changed by {ctx.revision.author} {int(age.total_seconds() // 60)}m ago (< {ctx.human_recency_minutes}m).",
            )
        if ctx.revision.is_emergency or ctx.revision.message.startswith(ctx.emergency_prefix):
            return SafetyDecision(
                allowed=False,
                requires_approval=True,
                escalate=False,
                blocking_guard="emergency",
                reason=f"Target matches emergency pattern ({ctx.emergency_prefix}).",
            )

    if ctx.self_heal_active:
        return SafetyDecision(
            allowed=False,
            requires_approval=False,
            escalate=True,
            blocking_guard="self_heal_ownership",
            reason="GitOps self-heal controller owns this object and would revert out-of-band changes.",
        )

    if ctx.in_sync_window:
        return SafetyDecision(
            allowed=False,
            requires_approval=True,
            escalate=False,
            blocking_guard="sync_window",
            reason="Controller sync window is currently active.",
        )

    if (
        ctx.idempotency_class != IdempotencyClass.IDEMPOTENT or not ctx.reversible
    ) and not ctx.human_approved:
        return SafetyDecision(
                allowed=False,
                requires_approval=True,
                escalate=False,
                blocking_guard="idempotency",
                reason=f"Action is {ctx.idempotency_class.value} (reversible={ctx.reversible}); human approval required.",
            )

    if len(ctx.blast_radius_services) > 3 and not ctx.human_approved:
        return SafetyDecision(
            allowed=False,
            requires_approval=True,
            escalate=False,
            blocking_guard="blast_radius",
            reason=f"Blast radius affects {len(ctx.blast_radius_services)} services; human approval required.",
        )

    if ctx.autonomy_level != AutonomyLevel.L3 and not ctx.human_approved:
        return SafetyDecision(
            allowed=False,
            requires_approval=True,
            escalate=False,
            blocking_guard="autonomy_level",
            reason=f"Autonomy level {ctx.autonomy_level.value} requires human approval.",
        )

    if not ctx.human_approved and ctx.autonomy_level != AutonomyLevel.L3:
        return SafetyDecision(
            allowed=False,
            requires_approval=True,
            escalate=False,
            blocking_guard="approval",
            reason="Human approval has not been granted.",
        )

    return SafetyDecision(allowed=True, requires_approval=False, escalate=False, reason="All safety guards passed.")
