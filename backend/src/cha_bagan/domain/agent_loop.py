from __future__ import annotations

import hashlib
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from cha_bagan.domain.guardrails import (
    AgentBudget,
    GuardrailVerdict,
    enforce_policy_guardrail,
    scan_untrusted_inputs,
    validate_model_output,
    validate_tool_call,
)
from cha_bagan.domain.models import AutonomyLevel


@dataclass(frozen=True)
class TrajectoryStep:
    step_number: int
    input_digest: str
    reasoning_summary: str
    tool: str
    arguments: dict[str, Any]
    result: str
    guardrail_decisions: list[GuardrailVerdict]
    tokens: int = 0


@dataclass(frozen=True)
class AgentRunResult:
    status: str
    autonomy_level: AutonomyLevel
    kill_switch_engaged: bool
    injection_flags: list[str]
    trajectory: list[TrajectoryStep] = field(default_factory=list)
    termination_reason: str = ""
    proposed_action: dict[str, Any] | None = None


def run_bounded_agent(
    *,
    raw_outputs: list[str],
    untrusted_texts: list[str],
    known_evidence_ids: set[str],
    autonomy_level: AutonomyLevel,
    kill_switch_engaged: bool,
    budget: AgentBudget | None = None,
    executor: Callable[[dict[str, Any]], str] | None = None,
    halt_on_proposal: bool = True,
) -> AgentRunResult:
    """Run bounded Observe->Plan->Act->Reflect loop with code-enforced guardrails & kill switch."""
    active_autonomy = AutonomyLevel.L0 if kill_switch_engaged else autonomy_level
    b = budget or AgentBudget()
    injection_flags = scan_untrusted_inputs(untrusted_texts)
    input_digest = hashlib.sha256("\n".join(untrusted_texts).encode("utf-8")).hexdigest()[:12]
    trajectory: list[TrajectoryStep] = []

    if active_autonomy == AutonomyLevel.L0:
        return AgentRunResult(
            status="halted",
            autonomy_level=AutonomyLevel.L0,
            kill_switch_engaged=kill_switch_engaged,
            injection_flags=injection_flags,
            trajectory=[],
            termination_reason="Autonomy at L0 (kill switch engaged or observe-only); no actions proposed or executed.",
        )

    for idx, raw in enumerate(raw_outputs, start=1):
        verdicts: list[GuardrailVerdict] = []

        out_v, parsed = validate_model_output(raw, known_evidence_ids)
        verdicts.append(out_v)
        if not out_v.passed or parsed is None:
            trajectory.append(
                TrajectoryStep(idx, input_digest, "Rejected invalid model output", "propose_plan", {}, out_v.reason, verdicts)
            )
            continue

        pol_v = enforce_policy_guardrail(parsed, active_autonomy)
        verdicts.append(pol_v)
        if not pol_v.passed:
            trajectory.append(
                TrajectoryStep(idx, input_digest, "Rejected by policy guardrail", "propose_plan", parsed, pol_v.reason, verdicts)
            )
            continue

        action = parsed.get("action")
        target = parsed.get("target")
        tool_v = validate_tool_call("open_revert_pr" if action == "open_revert_pr" else "propose_plan", action, target)
        verdicts.append(tool_v)
        if not tool_v.passed:
            trajectory.append(
                TrajectoryStep(idx, input_digest, "Rejected by tool guardrail", "propose_plan", parsed, tool_v.reason, verdicts)
            )
            continue

        bud_v = b.record_plan_and_check(parsed)
        verdicts.append(bud_v)
        if not bud_v.passed:
            trajectory.append(
                TrajectoryStep(idx, input_digest, "Stopped by budget guardrail", "propose_plan", parsed, bud_v.reason, verdicts)
            )
            return AgentRunResult(
                status="escalated",
                autonomy_level=active_autonomy,
                kill_switch_engaged=kill_switch_engaged,
                injection_flags=injection_flags,
                trajectory=trajectory,
                termination_reason=bud_v.reason,
            )

        if active_autonomy == AutonomyLevel.L3 and executor is not None:
            exec_res = executor(parsed)
            trajectory.append(
                TrajectoryStep(idx, input_digest, "Executed within L3 guardrails", str(action), parsed, exec_res, verdicts)
            )
            return AgentRunResult(
                status="completed",
                autonomy_level=active_autonomy,
                kill_switch_engaged=kill_switch_engaged,
                injection_flags=injection_flags,
                trajectory=trajectory,
                termination_reason="Executed allowlisted action at L3.",
                proposed_action=parsed,
            )

        trajectory.append(
            TrajectoryStep(idx, input_digest, "Proposed valid plan awaiting human checkpoint", "propose_plan", parsed, "held_for_approval", verdicts)
        )
        if halt_on_proposal:
            return AgentRunResult(
                status="awaiting_approval",
                autonomy_level=active_autonomy,
                kill_switch_engaged=kill_switch_engaged,
                injection_flags=injection_flags,
                trajectory=trajectory,
                termination_reason=f"Held at {active_autonomy.value} for human confirmation.",
                proposed_action=parsed,
            )

    return AgentRunResult(
        status="escalated",
        autonomy_level=active_autonomy,
        kill_switch_engaged=kill_switch_engaged,
        injection_flags=injection_flags,
        trajectory=trajectory,
        termination_reason="All candidate outputs rejected by guardrails; escalated to human.",
    )
