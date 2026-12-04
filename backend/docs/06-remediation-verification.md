# Backend phase 06 — Remediation Verification

## Goal
Implement R4–R6/R11/R12 safety, Git Saga, verification and closure.

## Before editing
Read `AGENTS.md`, `CONTEXT.md`, `shared/API_CONTRACT.md` and `backend/AGENTS.md` from repository root. Read the previous phase's evidence in `backend/PROGRESS.md`. Inspect existing files before creating anything. Paths below are relative to repository root; adapt only with a recorded reason. Do not overwrite working code or claim tests not run.

## Files to implement or update
`backend/src/ops/domain/{safety,commands}.py`, `backend/src/ops/application/{saga,outbox}.py`, `backend/src/ops/adapters/remediation/{simulated,git_pr}.py`, `backend/src/ops/application/stages/{decide,remediate,verify}.py`, `backend/config/policies.yaml`.

## Ordered execution
1. Implement ordered guards and explicit outcomes ALLOW/HOLD/REFUSE.
2. Bind approvals to actor, plan version and exact arguments.
3. Reserve command key and dispatch through durable outbox.
4. Implement simulated and local Git PR Saga, reverse compensations and crash reconciliation.
5. Verify cause and symptom independently with hold window.
6. Require human closure; retain failed verification and escalation.

## Detailed implementation specification
### Decide (R4)
Order ladder retry/backoff → refresh → circuit-break → fallback → rollback → quarantine → escalate, choose lowest effective safe action rather than run every step. Classify idempotent/non-idempotent/irreversible, reversibility, affected scope, preconditions and rollback/compensation. Never blindly restart healthy caller. Safety chain in mandated order: human recency → emergency → self-heal ownership → sync window → idempotency → blast radius → autonomy → approval. A guard returns permit/hold/refuse with reason and evidence. Recent identified human <30 min or emergency → no auto revert; exact human approval where policy allows. Out-of-band self-heal conflict → refuse, not bypass with approval; Git-native proposal may proceed through separate checks. Re-evaluate state and policy at dispatch. Global kill switch always enforced before side effects. Store policy version and guard results.

### Remediate (R5, R11)
Demo simulated adapter for baseline; advanced Git Saga: safety chain → field-level revert PR → named human approval + CI → merge/sync confirmation → verify. All R11 Git remediation at least L1 human confirmation; execution requires exact approved action. Resolve unrelated diff conflicts by compare-and-set field revert; if target field changed, require review. Do not disable controller or write live cluster. Local simulated GitOps/controller adapter reports sync window, desired/live state and Argo/Flux behavior (including Flux ten-minute silent regression); distinguish simulated from real Git PR. Every Saga step durable with compensation; reverse completed compensable steps on failure, never claim merged Git change can be undone without a new authorized revert. Record blocked compensation and escalate. Idempotency and outbox as above. Approval timeouts escalate. Never loop on failed remediation.

### Verify (R6, R12)
Cause removed = desired/live field and change/sync evidence; symptom resolved = fresh R8 evaluator confirms recovery with configurable hold period. Track independently. If revert succeeds but retries sustain overload, record cause removed/symptom persists, propose held load shedding and escalate rather than repeat rollback. Failed/insufficient verification does not close. Return to planning with reason only within budget; human takeover otherwise. Human closure only from VERIFYING after verification, record budget consumed. Platform remains readable while observed service down.

## Acceptance gate
Recent human and controller conflict held/refused correctly; concurrent replay applies once; Git failure compensates; M persists despite cause removed; no false closure.

## Handoff
Update `backend/PROGRESS.md` with changed files, commands and actual outputs, requirement coverage, known gaps and next phase. Commit only if requested. Do not advance if a required gate failed; record the blocker and continue only independent work.
