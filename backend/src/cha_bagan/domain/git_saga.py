from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from cha_bagan.domain.change_attribution import NormalizedChange, normalize_change_event


@dataclass(frozen=True)
class GitOpsControllerState:
    controller: str
    self_heal: bool
    deny_sync_window_active: bool
    reconcile_interval: str | None
    predicts_silent_regression: bool
    notes: list[str] = field(default_factory=list)


def analyze_gitops_context(context: dict[str, Any]) -> GitOpsControllerState:
    """Inspect controller mode, active deny sync windows, and Flux-style silent regression risk."""
    controllers = context.get("controllers", [])
    ctrl = controllers[0] if controllers else {}
    name = str(ctrl.get("name", "unknown"))
    self_heal = bool(ctrl.get("self_heal", False))
    interval = ctrl.get("interval")

    sync_windows = context.get("sync_windows", [])
    deny_active = any(
        w.get("kind") == "deny" and bool(w.get("active_at_end", False)) for w in sync_windows
    )

    notes: list[str] = []
    predicts_silent = False
    if name == "flux" and interval:
        predicts_silent = True
        notes.append(f"Flux controller reconciles every {interval}; out-of-band changes silently regress.")
    if deny_active:
        notes.append("Active deny sync window blocks GitOps auto-sync and prevents self-heal during window.")
    if self_heal and not deny_active:
        notes.append("Self-heal enabled; out-of-band fixes will be reverted.")

    return GitOpsControllerState(
        controller=name,
        self_heal=self_heal,
        deny_sync_window_active=deny_active,
        reconcile_interval=str(interval) if interval else None,
        predicts_silent_regression=predicts_silent,
        notes=notes,
    )


@dataclass(frozen=True)
class FieldRevertPlan:
    safe_field_revert: bool
    target_field: str
    new_value: str
    preserved_emergency_fields: list[str]
    conflict_reason: str | None = None


def plan_field_level_revert(
    *,
    target_object: str,
    target_field: str,
    desired_value: str,
    raw_changes: list[dict[str, Any]],
) -> FieldRevertPlan:
    """Compare-and-set field-level revert that preserves unrelated EMERGENCY- commits on the same object."""
    normalized: list[NormalizedChange] = [
        normalize_change_event(c)
        for c in raw_changes
        if target_object in str(c.get("path") or c.get("resource") or c.get("object") or "")
    ]
    preserved: list[str] = []
    target_changed_later = False

    seen_target = False
    for ch in normalized:
        if ch.field_name == target_field:
            if seen_target:
                target_changed_later = True
            seen_target = True
        elif ch.is_emergency and ch.field_name:
            preserved.append(f"{ch.field_name} ({ch.message})")

    if target_changed_later:
        return FieldRevertPlan(
            safe_field_revert=False,
            target_field=target_field,
            new_value=desired_value,
            preserved_emergency_fields=preserved,
            conflict_reason=f"Target field {target_field} changed again after the offending commit; manual review required.",
        )

    return FieldRevertPlan(
        safe_field_revert=True,
        target_field=target_field,
        new_value=desired_value,
        preserved_emergency_fields=preserved,
    )


@dataclass(frozen=True)
class SagaStep:
    name: str
    compensable: bool = True


@dataclass(frozen=True)
class SagaExecutionResult:
    succeeded: bool
    completed_steps: list[str]
    compensated_steps: list[str]
    failed_step: str | None = None
    reason: str = ""


def run_git_remediation_saga(
    steps: list[SagaStep],
    execute_step: Callable[[SagaStep], bool],
    compensate_step: Callable[[SagaStep], None],
) -> SagaExecutionResult:
    """Execute Git remediation Saga and run compensations in reverse order on failure."""
    completed: list[SagaStep] = []
    for step in steps:
        if execute_step(step):
            completed.append(step)
            continue
        compensated: list[str] = []
        for done in reversed(completed):
            if done.compensable:
                compensate_step(done)
                compensated.append(done.name)
        return SagaExecutionResult(
            succeeded=False,
            completed_steps=[s.name for s in completed],
            compensated_steps=compensated,
            failed_step=step.name,
            reason=f"Saga failed at {step.name}; compensated {len(compensated)} step(s) in reverse.",
        )
    return SagaExecutionResult(
        succeeded=True,
        completed_steps=[s.name for s in completed],
        compensated_steps=[],
        reason="All Saga steps completed.",
    )
