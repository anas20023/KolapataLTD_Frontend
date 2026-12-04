# Recovery Ladder, Safety Guardrails, and Independent Verification

## Ordered Recovery Ladder (Lowest Blast Radius First)
1. `retry_with_backoff` (L3 allowlisted if idempotent & reversible)
2. `refresh` (L3 allowlisted)
3. `circuit_break` (single-route bounded circuit break)
4. `fall_back` (degraded fallback path)
5. `roll_back` / `open_revert_pr` (targeted field-level compare-and-set revert PR; minimum L1/L2 human approval)
6. `quarantine`
7. `escalate_to_human`

## Deterministic Safety Chain (Code-Enforced Outside the Model)
Every proposed action evaluates guards in strict order before dispatch:
1. **Kill Switch**: If engaged in shared DB settings, autonomy immediately drops to `L0` and all writes halt.
2. **Human Recency (< 30 min)** & **Emergency Pattern (`EMERGENCY-`)**: Refuses automated revert; holds for named human approval.
3. **Self-Heal Ownership**: Refuses out-of-band cluster mutation when ArgoCD/Flux `self_heal=true` actively reconciles the path; requires Git-native workflow instead.
4. **Sync Window**: Respects GitOps deny sync windows.
5. **Idempotency & Scoped Digest**: Action executions bind to canonical `(plan_version, action_digest)` and unique idempotency keys.
6. **Cause-Removed vs Symptom-Resolved**: Post-action verification checks both control-plane field state removal and fresh SLO recovery telemetry over a hold window. If retries sustain saturation after config fix, hold mitigation and escalate instead of looping rollbacks.
