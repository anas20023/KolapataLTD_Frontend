# ADR-0004: GitOps Conflict Avoidance & Verification Saga

- **Status**: Accepted
- **Date**: 2026-12-04
- **Scope**: `domain/safety.py`, `domain/git_saga.py`, `domain/verification.py`

## Context
Automated remediation against GitOps-managed meshes fails dangerously when a human engineer recently deployed an emergency change (< 30 min), when an active ArgoCD/Flux self-heal controller reverts out-of-band patches (Scenario G), when a deny sync window blocks deployment, or when concurrent commits touch adjacent manifest fields. Furthermore, reverting a broken config does not always immediately clear downstream retry storms (Scenario M).

## Decision
1. **Ordered 8-Guard Safety Chain (`safety.py`)**: Evaluate `human_recency -> emergency -> self_heal_ownership -> sync_window -> idempotency -> blast_radius -> autonomy_level -> approval` before dispatch. Recent identified human or `EMERGENCY-` changes refuse automatic revert; active out-of-band self-heal conflicts are refused rather than bypassed (`tests/test_safety.py`, `tests/test_scenarios_a_to_h.py`).
2. **Compare-and-Set Field-Level Git Saga (`git_saga.py`)**: Plan field-level reverts rather than coarse commit reverts when unrelated manifest fields changed; escalate if the target field itself drifted. Record each saga step with reverse compensation semantics, and detect ArgoCD sync blocks and Flux 10-minute silent regressions.
3. **Cause-Removed vs Symptom-Resolved Split (`verification.py`)**: Track live desired-state/config removal (`cause_removed`) independently from R8 SLO burn recovery (`symptom_resolved`). When cause is removed but retries sustain load (Scenario M), hold load-shedding mitigation and escalate instead of looping rollbacks (`tests/test_r11_r12_r14.py`).

## Consequences
- **Positive**: Prevents GitOps controller thrashing, protects active emergency human interventions, and avoids infinite rollback loops on metastable failures.
- **Trade-off**: Requires named human approval and CI/sync gates (`L1`/`L2`) for all Git remediation PRs rather than zero-touch production merges.
