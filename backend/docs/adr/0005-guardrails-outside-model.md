# ADR-0005: Bounded Agent & Deterministic Guardrails Outside the Model

- **Status**: Accepted
- **Date**: 2026-12-04
- **Scope**: `domain/guardrails.py`, `domain/agent_loop.py`, `adapters/reasoning.py`

## Context
LLM reasoning helps correlate ambiguous evidence and rank candidate root causes, but raw telemetry, commit messages, and log lines can carry prompt injections (Scenario Q), and models can hallucinate JSON formats, invent evidence IDs, suggest out-of-policy cluster deletions, escalate their own autonomy, or loop infinitely on identical plans (Scenario R, `fixtures/agentic/llm-faults.json`).

## Decision
Keep all authority, validation, state transitions, and safety gates deterministically outside the model:
1. **5-Layer Guardrails (`guardrails.py`)**:
   - **Input**: `scan_untrusted_inputs` flags prompt-injection payloads in logs/commits while preserving raw text for audit and continuing real attribution.
   - **Tool**: `validate_tool_call` restricts execution to allowlisted typed tools and blocks destructive targets (e.g., `kubectl_delete_namespace`).
   - **Output**: `validate_model_output` strictly validates structured output schemas and verifies that every cited evidence ID exists in the run's real evidence set.
   - **Policy**: `enforce_policy_guardrail` blocks self-escalation (e.g., model requesting `L3` above permitted policy) and defers safety classification to the domain chain.
   - **Budget**: `AgentBudget.record_plan_and_check` tracks all steps/attempts (including rejected plans) and halts/escalates on repeated identical plan hashes or budget exhaustion.
2. **Bounded Loop, Autonomy & Kill Switch (`agent_loop.py`, `api.py`)**: `run_bounded_agent` enforces `L0`–`L3`, drops runs to `L0` on kill-switch engagement (`POST /api/v1/controls/kill-switch`), and persists every `TrajectoryStep`.
3. **Reasoning Adapter Strategy (`reasoning.py`)**: Route LLM calls through `LlmReasoningAdapter` with HTTPX timeouts and circuit-breaker fallback to `DeterministicRulesReasoningAdapter`; provide `FaultReplayReasoningAdapter` to regression-test all fault classes from `llm-faults.json` (`tests/test_p3_agent_and_i_to_r.py`).

## Consequences
- **Positive**: Untrusted logs or failing LLM outputs cannot fabricate evidence, bypass approvals, mutate cluster namespaces, or loop indefinitely; degraded LLM connectivity safely falls back to deterministic rules.
- **Trade-off**: Novel scenarios without sufficient deterministic telemetry route to `NEEDS_REVIEW` rather than speculative model synthesis.
