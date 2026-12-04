from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class VerificationAssessment:
    cause_removed: bool
    symptom_resolved: bool
    hold_satisfied: bool
    metastable_retry_storm: bool
    proposed_next_step: str | None
    summary: str


def evaluate_recovery_state(
    *,
    desired_live_reverted: bool,
    sli_recovered: bool,
    retry_ratio: float,
    hold_minutes_elapsed: int,
    required_hold_minutes: int = 5,
    retry_storm_threshold: float = 0.05,
) -> VerificationAssessment:
    """Separate cause_removed from symptom_resolved and detect metastable retry storms."""
    hold_ok = hold_minutes_elapsed >= required_hold_minutes

    if desired_live_reverted and not sli_recovered and retry_ratio >= retry_storm_threshold:
        return VerificationAssessment(
            cause_removed=True,
            symptom_resolved=False,
            hold_satisfied=False,
            metastable_retry_storm=True,
            proposed_next_step="held_load_shedding",
            summary="Cause removed, symptom persists due to metastable retry storm; propose held load-shedding instead of rollback loop.",
        )

    if desired_live_reverted and sli_recovered and hold_ok:
        return VerificationAssessment(
            cause_removed=True,
            symptom_resolved=True,
            hold_satisfied=True,
            metastable_retry_storm=False,
            proposed_next_step=None,
            summary="Cause removed and symptom resolved across hold period; eligible for human closure.",
        )

    return VerificationAssessment(
        cause_removed=desired_live_reverted,
        symptom_resolved=sli_recovered,
        hold_satisfied=hold_ok,
        metastable_retry_storm=False,
        proposed_next_step="wait_hold" if (desired_live_reverted and sli_recovered) else "escalate_or_replan",
        summary="Recovery incomplete or hold period not yet satisfied.",
    )
