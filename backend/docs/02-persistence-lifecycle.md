# Backend phase 02 — Persistence Lifecycle

## Goal
Create durable shared incident state, projections and audit.

## Before editing
Read `AGENTS.md`, `CONTEXT.md`, `shared/API_CONTRACT.md` and `backend/AGENTS.md` from repository root. Read the previous phase's evidence in `backend/PROGRESS.md`. Inspect existing files before creating anything. Paths below are relative to repository root; adapt only with a recorded reason. Do not overwrite working code or claim tests not run.

## Files to implement or update
`backend/src/ops/domain/{models,lifecycle,events,commands}.py`, `backend/src/ops/adapters/persistence/`, `backend/src/ops/application/{projections,outbox}.py`, `backend/alembic/`, `backend/tests/{unit,integration}/`.

## Ordered execution
1. Model immutable events and versioned aggregates.
2. Define repository and unit-of-work ports.
3. Create migrations and indexes.
4. Append events, update projections, enqueue jobs atomically.
5. Test replay, invalid transitions, duplicate commands and concurrent writes.

## Detailed implementation specification
## 4. Persistence and consistency
Use immutable raw observation records with source, original payload, normalized fields, event time, ingest time and dedup identity. Request identity includes request ID, attempt, route, entity and window; distinguish retries from duplicates. Metric counters: series identity + timestamp; logs/spans stable source identity; change event source/id/version. Unknown identities stay in review. Do not conflate similar names or rewrite history.

Suggested tables: services, graph_edges, slo_config_versions, observations, change_events, evidence_links, incident_events (aggregate_id, version, event_id, type, actor, occurred_at, payload), incident_projection, plans (version, canonical action digest), approvals (actor/role/exact digest/expiry/rationale), action_executions (unique scoped idempotency_key, digest, outcome), saga_steps, outbox (unique event/job ID, lease, attempts), agent_runs, agent_steps, corrections, verification_records, closure_records, alerts, scenario_runs. Use JSONB for heterogeneous data, explicit columns for identity and lookup, indexes on time/entity/run/status. Large telemetry stays in telemetry stores; event records retain stable evidence references and essential snapshots.

Events authoritative, projections rebuildable. Append with expected aggregate version in one transaction with projection and outbox. At-least-once dispatch + idempotent consumers, not magical exactly-once delivery. Action transaction reserves unique key and persists intent. Worker checks approval/version/guards again before effects; adapter reconciles prior effect by durable command marker after crash, then stores outcome. Same key + same digest returns original outcome and appends replay event; different digest returns conflict. In-flight duplicate does not dispatch again. Avoid claiming exactly-once external effects unless adapter proves reconciliation. Simulated effect and result can commit atomically. Git PR use unique branch/command marker and query existing PR on recovery. Fail closed if audit/store unavailable.

## 7. Lifecycle and API
States per §9: DETECTED→ATTRIBUTING→ATTRIBUTED or NEEDS_REVIEW; NEEDS_REVIEW→ATTRIBUTING with input; ATTRIBUTED→PLANNING→AWAITING_APPROVAL or EXECUTING; rejection→NEEDS_REVIEW; approved→EXECUTING→VERIFYING→RESOLVED only with human closure; failed verify→PLANNING or ESCALATED; ESCALATED→PLANNING on human resume; reopened RESOLVED→ATTRIBUTING with original closure preserved. Track processing vs human review separately. State transition command validates expected version. Write refusal and escalation events; never mutate history.

Prefix `/api/v1`. GET /services, /slo, /observations, /incidents, /incidents/{id}, /revisions, /history/{id}, /topology, /approvals, /agent/runs, /agent/runs/{id}, /platform/status, /alerts, /scenarios, /runs/{id}, /events. PATCH /slo/{id} config version, /incidents/{id} permitted severity/review change. POST /incidents/{id}/attribution (confirm/correct/decline + evidence/rationale/version), /plans (candidate and action proposals), /approvals (plan_version/action_digest/decision/rationale), /actions (action_id/idempotency_key/dry_run), /verification (request evaluator, never accept arbitrary recovered bool), /closure (rationale/version), /reopen, /resume. POST /scenarios/{id}/runs (seed, fixture variant, adapter), /runs/{id}/faults, /agent/runs/{id}/takeover, /controls/autonomy, /controls/kill-switch. Health routes outside prefix. Freeze OpenAPI with frontend.

Incident detail DTO: id, summary, severity/reason, status, review_status, version, run_id, stage_results, slo (counts/windows/exclusions/coverage), impact, attribution (candidates/evidence/gaps), plan, actions, verification, agent_run_id, history links, timestamps, permitted_commands (advisory). Missing values nullable with reason, not fabricated. List endpoints paginated via `meta.pagination`; query evidence by exact ID. SSE event IDs backed by DB outbox/event log; reconnect after `Last-Event-ID`; snapshot refresh on gap. Polling fallback. 202 for queued work and run/job ID.

Validation order: field/type → identifier resolution → idempotency → authorization/approval → state preconditions. Authenticated demo actor resolved server-side, not trusted request body; seeded role accounts fine. Standardized `{success, data, meta, error}` envelope per `backend/docs/API_RESPONSE_ARCHITECTURE.md`: 422 `VALIDATION_ERROR`, 400 `INVALID_REQUEST`, 401 `UNAUTHORIZED`, 403 `FORBIDDEN`, 404 `RESOURCE_NOT_FOUND`, 409 conflicts (`APPROVAL_REQUIRED`, `STALE_RESOURCE_VERSION`, `SAFETY_CHECK_FAILED`, `INVALID_STATE_TRANSITION`, `VERIFICATION_FAILED`, `IDEMPOTENCY_CONFLICT`), 503 unavailable (`SERVICE_UNAVAILABLE`, `AI_PROVIDER_ERROR`, `TELEMETRY_UNAVAILABLE`). Replay same completed command 200 original result inside `ApiResponse` plus recorded replay even after state advances (authenticate caller before exposing outcome). Never accept unverified IDs. No endpoint permits direct state assignment to RESOLVED.

## Acceptance gate
Migrate fresh PostgreSQL; rebuild projections from events; concurrent writers cannot silently overwrite; closure without recorded verification rejected.

## Handoff
Update `backend/PROGRESS.md` with changed files, commands and actual outputs, requirement coverage, known gaps and next phase. Commit only if requested. Do not advance if a required gate failed; record the blocker and continue only independent work.
