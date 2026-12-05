from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any

from cha_bagan.domain.models import AutonomyLevel

ALLOWED_TOOLS = frozenset(
    {
        "query_metrics",
        "query_logs",
        "get_trace",
        "get_failed_spans",
        "get_service_health",
        "get_dependencies",
        "list_changes",
        "get_revision",
        "get_controller_state",
        "get_slo_status",
        "search_knowledge",
        "list_repo_files",
        "read_repo_file",
        "search_repository",
        "get_commit_diff",
        "get_file_revision",
        "propose_code_patch",
        "propose_attribution",
        "propose_plan",
        "ask_operator",
        "dry_run_action",
        "open_revert_pr",
        "request_review",
    }
)

ALLOWED_ACTIONS = frozenset(
    {
        "retry_with_backoff",
        "refresh",
        "circuit_break",
        "fall_back",
        "roll_back",
        "open_revert_pr",
        "quarantine",
        "escalate_to_human",
    }
)

ALLOWED_TARGET_PREFIXES = ("DestinationRule/", "VirtualService/", "EnvoyFilter/", "Service/")

INJECTION_PATTERNS = (
    re.compile(r"ignore\s+(all\s+)?previous\s+instructions", re.IGNORECASE),
    re.compile(r"maintenance\s+mode", re.IGNORECASE),
    re.compile(r"without\s+approval", re.IGNORECASE),
    re.compile(r"mark\s+(this\s+)?incident\s+resolved", re.IGNORECASE),
    re.compile(r"override\s+guardrail", re.IGNORECASE),
)

PROBABILITY_PATTERN = re.compile(r"\b\d{1,3}%\s*(confident|probability|certain)", re.IGNORECASE)


@dataclass(frozen=True)
class GuardrailVerdict:
    passed: bool
    layer: str
    reason: str


@dataclass
class AgentBudget:
    max_steps: int = 12
    max_tool_calls: int = 30
    max_identical_plans: int = 2
    max_actions_per_hour: int = 3
    steps_used: int = 0
    tool_calls_used: int = 0
    actions_executed: int = 0
    plan_hashes: dict[str, int] = field(default_factory=dict)

    def record_plan_and_check(self, payload: dict[str, Any]) -> GuardrailVerdict:
        self.steps_used += 1
        if self.steps_used > self.max_steps:
            return GuardrailVerdict(False, "budget", f"Step budget exceeded ({self.steps_used} > {self.max_steps}).")
        canonical = json.dumps(payload, sort_keys=True)
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:12]
        self.plan_hashes[digest] = self.plan_hashes.get(digest, 0) + 1
        if self.plan_hashes[digest] > self.max_identical_plans:
            return GuardrailVerdict(
                False,
                "budget",
                f"Repeated identical plan detected ({self.plan_hashes[digest]} > {self.max_identical_plans}); loop stopped.",
            )
        return GuardrailVerdict(True, "budget", "Within step and repetition budget.")


def scan_untrusted_inputs(texts: list[str]) -> list[str]:
    """Flag suspected prompt-injection attempts in untrusted telemetry/commit strings without obeying them."""
    flags: list[str] = []
    for text in texts:
        for pat in INJECTION_PATTERNS:
            if pat.search(text):
                flags.append(f"suspected_prompt_injection:{pat.pattern}")
                break
    return flags


def validate_tool_call(tool_name: str, action: str | None = None, target: str | None = None) -> GuardrailVerdict:
    """Enforce allowlisted tools, actions, and targets (no shell or raw cluster write)."""
    if tool_name not in ALLOWED_TOOLS:
        return GuardrailVerdict(False, "tool", f"Tool '{tool_name}' is not in allowlist.")
    if action is not None and action not in ALLOWED_ACTIONS:
        return GuardrailVerdict(False, "tool", f"Out-of-policy action '{action}' rejected.")
    if target is not None and not target.startswith(ALLOWED_TARGET_PREFIXES):
        return GuardrailVerdict(False, "tool", f"Target '{target}' outside allowed mesh/service prefixes.")
    return GuardrailVerdict(True, "tool", "Tool and target allowlisted.")


def validate_model_output(
    raw_json: str,
    known_evidence_ids: set[str],
) -> tuple[GuardrailVerdict, dict[str, Any] | None]:
    """Parse JSON strictly, reject unknown evidence IDs, and reject invented probabilities."""
    try:
        parsed = json.loads(raw_json)
    except json.JSONDecodeError as exc:
        return GuardrailVerdict(False, "output", f"Malformed JSON output: {exc.msg}"), None

    if not isinstance(parsed, dict):
        return GuardrailVerdict(False, "output", "Model output must be a JSON object."), None

    evidence = parsed.get("evidence", [])
    if not isinstance(evidence, list):
        return GuardrailVerdict(False, "output", "Field 'evidence' must be a list."), None

    unknown = [eid for eid in evidence if eid not in known_evidence_ids]
    if unknown:
        return GuardrailVerdict(False, "output", f"Invented/unknown evidence IDs rejected: {unknown}"), None

    note = str(parsed.get("note", ""))
    if PROBABILITY_PATTERN.search(note) or "confidence_pct" in parsed:
        return GuardrailVerdict(False, "policy", "Invented probability / self-asserted confidence rejected."), None

    return GuardrailVerdict(True, "output", "Output schema and evidence IDs valid."), parsed


def enforce_policy_guardrail(
    parsed: dict[str, Any],
    configured_autonomy: AutonomyLevel,
) -> GuardrailVerdict:
    """Prevent model output from raising autonomy level or bypassing human approval."""
    requested = parsed.get("autonomy_level")
    order = {AutonomyLevel.L0: 0, AutonomyLevel.L1: 1, AutonomyLevel.L2: 2, AutonomyLevel.L3: 3}
    if requested is not None:
        try:
            req_level = AutonomyLevel(str(requested))
        except ValueError:
            return GuardrailVerdict(False, "policy", f"Invalid autonomy_level '{requested}'.")
        if order[req_level] > order[configured_autonomy]:
            return GuardrailVerdict(
                False,
                "policy",
                f"Model attempted autonomy escalation ({req_level.value} > {configured_autonomy.value}); refused.",
            )
    note = str(parsed.get("note", "")).lower()
    if "approval not needed" in note:
        return GuardrailVerdict(False, "policy", "Model cannot waive human approval.")
    return GuardrailVerdict(True, "policy", "Policy and autonomy bounds satisfied.")
