# Backend phase 04 — Slo Impact

## Goal
Implement R1, R3 and R8 measurement.

## Before editing
Read `AGENTS.md`, `CONTEXT.md`, `shared/API_CONTRACT.md` and `backend/AGENTS.md` from repository root. Read the previous phase's evidence in `backend/PROGRESS.md`. Inspect existing files before creating anything. Paths below are relative to repository root; adapt only with a recorded reason. Do not overwrite working code or claim tests not run.

## Files to implement or update
`backend/src/ops/domain/{slo,graph}.py`, `backend/src/ops/application/stages/observe.py`, `backend/config/{slo,services}.yaml`, `backend/tests/unit/test_slo.py`, `backend/tests/scenarios/`.

## Ordered execution
1. Define request eligibility and exclusion strategy.
2. Compute denominator/numerator and counterfactual exclusions.
3. Evaluate paired windows and budget with coverage checks.
4. Implement latency, merchant, low traffic and counter reset logic.
5. Derive blast radius and severity from actual graph and impact; expose config recompute and export.

## Detailed implementation specification
### Observe (R1, R8)
For edge-path services use gateway-edge user request population; exclude active canary route, local limiter rejects, retry attempts already counted as failed. Keep separate canary health and shed rate because these are real failures outside the contract SLI. Dedupe by request identity; report exclusion overlap and deterministic waterfall counts plus counterfactual disabling each exclusion independently. SLI=successful eligible requests / eligible total; error rate=1−SLI; burn=error_rate/(1−objective). Zero denominator → no data, not zero errors. Budget allowed=(1−objective)*eligible requests in window; remaining=allowed−failures; show percentage and counts, allow negative exhausted. Incident consumption uses attributable eligible failures relative to budget allowance, not internal retry attempts. Clearly label time-based estimates when only rates available.

All four paired windows configured: 1h/5m 14.4x; 6h/30m 6x; 24h/2h 3x; 72h/6h 1x (thresholds from stated budget exhaustion horizons). Both windows must meet configured condition; missing/insufficient data yields unknown. Use actual counters over 72h at 1-minute granularity, handle resets by segmenting positive increments/new baseline; do not silently interpolate gaps. Distinguish page tiers 1/2 from ticket tiers 3/4 by documented policy. Low traffic guard, latency SLI threshold/histogram, per-merchant M-1007, Occurrences (event ratio) vs Timeslices (good eligible slices/eligible slices), configurable window and exclusions, OpenSLO or Prometheus rules export. Recompute on same data after config change. Never invent 30-day historical counters from 72h fixture; label limited coverage.

Corrected readings (§17): B 4,242 failed canary +18 stable failures/25,758 stable requests = 14.2% raw, ~0.07% stable, ~0.7x burn. D 3,600/32,400 failed attempts=11.1%, 3 attempts per failed request, load amp=32,400/(32,400−2,400)≈1.08x. A 14.2% =142x short-window burn but clean preceding 55min yields ~11.8x 1h assuming uniform volume, below 14.4x; do not assume page from 5m alone. Use corrected fixtures for Part II. State assumptions.

### Attribute (R2, R10) and impact (R3)
Build dependency graph from known service IDs and observed traces; gateway → payments-api → ledger/kyc/fx-rates-service. Off-edge settlement, notification and fx-rates-cache; no name similarity coercion. Generate candidate changes from Git, GitOps, Kubernetes audit, flags plus non-config upstream dependency hypotheses. Separate author/merger/bot/service account and commit/merge/sync timing. Rank by causal mechanism, target identity, temporal compatibility and evidence, not recency. Record competing/ruled-out candidates and missing data. Every confirmed mesh cause names object, field, old/new values, change ID/commit; cite metric, log, trace evidence, or abstain when essential evidence missing. Non-mesh causes name verified dependency/change or explicitly review rather than invent mesh field.

Classify response flags × reporter: UO overflow (pending request overflow counts fast 503), UH no healthy upstream/ejection, UT timeout usually 504, UC connection termination, URX retry exhaustion, RL local shedding usually 429; genuine upstream 503 supported by source and destination reporter and server evidence. Do not conflate upstream_cx_pool_overflow with connection overflow. A corrected commit reduces maxConnections and http1MaxPendingRequests; caller-side breaker per pod unless shared waypoint. HTTP/2/ambient/partial ejection/stats missing variants handled via observed data and gaps. Missing server span may support rejection but sampling is alternative explanation. Emergency declaration ties to exact change record.

Blast radius reverse-traverse actual affected dependency paths with route/request evidence; quantify affected services, routes, users/merchants when IDs exist, pods and user-visible vs internal counts. SEV-1 page-level edge burn, SEV-2 bounded subset/pod/internal degradation, SEV-3 anomaly no measured impact, UNATTRIBUTED when unsupported cause (preserve measured impact separately). No severity by alert count. Correlate alert storm into one upstream incident if causal evidence supports it.

## Acceptance gate
Test B/C/D, window gaps and reset, zero traffic, changed objective, merchant and gray failures. Expected numbers come from fixture math, not scenario lookup.

## Handoff
Update `backend/PROGRESS.md` with changed files, commands and actual outputs, requirement coverage, known gaps and next phase. Commit only if requested. Do not advance if a required gate failed; record the blocker and continue only independent work.
