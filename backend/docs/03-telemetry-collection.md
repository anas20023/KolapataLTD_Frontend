# Backend phase 03 — Telemetry Collection

## Goal
Implement R7 collection and R9 evidence query adapters.

## Before editing
Read `AGENTS.md`, `CONTEXT.md`, `shared/API_CONTRACT.md` and `backend/AGENTS.md` from repository root. Read the previous phase's evidence in `backend/PROGRESS.md`. Inspect existing files before creating anything. Paths below are relative to repository root; adapt only with a recorded reason. Do not overwrite working code or claim tests not run.

## Files to implement or update
`backend/src/ops/adapters/telemetry/{fixtures,prometheus,loki,tempo,normalize}.py`, `backend/src/ops/application/stages/{collect,correlate}.py`, `infra/{otel-collector,prometheus,loki,tempo}.yaml`, `backend/tests/contracts/`.

## Ordered execution
1. Import supplied official fixtures; validate schemas and mark missing inputs.
2. Implement fixture and live query adapters behind ports.
3. Start Collector and signal backends; replay through OTLP and Prometheus receiver.
4. Normalize attributes and join evidence by exact IDs.
5. Inject gaps and verify bounded queries and deduplication.

## Detailed implementation specification
## 5. Eight-stage pipeline
Each stage takes typed input and emits typed result, evidence IDs, gaps, timing, disposition CONTINUE/HOLD/STOP and reason. Persist stage completion. Resume from durable state, not in-memory conversation. Stages may stop legitimately. No scenario ID branching to expected answer.

### Collect (R7)
Real OTel Collector Contrib with OTLP and Prometheus receivers; memory_limiter, resource, transform semantic-convention normalization, tail_sampling retaining errors, batch. Metrics to Prometheus (scrape collector exporter or supported remote write), logs OTLP HTTP to Loki, traces OTLP to Tempo. Use separate pipelines; tail sampling only traces, maintain trace affinity to sampler. Keep original attributes, normalize old/new HTTP status keys and service names at boundary using explicit mapping. Replay data via collector, not direct seeded dashboards. Detect broken traceparent, split tail sampler, missing exemplars; record gaps. 90s Collector outage: bounded buffering/retry, explicit data gaps and dedup on replay; never interpret missing data as healthy. Fixture files referenced by statement are not all embedded in uploaded PDF; import official bundle when available. Synthetic generators must be documented and labeled, not presented as official fixtures.

### Correlate (R9)
Query live backends: Prometheus query_range, Loki query_range, Tempo trace/search via TraceQL. Store exact query/time/labels and stable evidence links. Join exact trace_id, x-request-id, exemplars and normalized labels; report join failures, sample gaps and orphan CLIENT spans. Bound query ranges, concurrency, rows, timeout and retries; cache identical reads briefly by run/source/window. Never query production. Preserve missing stats as missing, not zero.

## Acceptance gate
All three real signals queryable; evidence links resolve; failed joins visible; outage does not invent healthy data or duplicate observations.

## Handoff
Update `backend/PROGRESS.md` with changed files, commands and actual outputs, requirement coverage, known gaps and next phase. Commit only if requested. Do not advance if a required gate failed; record the blocker and continue only independent work.
