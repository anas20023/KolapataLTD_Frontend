# ADR-0002: Telemetry Normalization & Paired-Window SLO Semantics

- **Status**: Accepted
- **Date**: 2026-12-04
- **Scope**: `domain/telemetry_ingest.py`, `domain/sli.py`, `domain/slo_72h.py`, `config/slo.yaml`

## Context
Service-mesh failures frequently distort naive metrics: canary traffic skews stable error rates, local rate limiting skews upstream failure attribution, client retries amplify internal error counts, Prometheus counters reset on pod restarts, and OTel Collector outages create telemetry blind spots.

## Decision
1. **Boundary Normalization (`telemetry_ingest.py`)**: Normalize legacy and modern OTel semantic conventions at ingest, deduplicate replayed spans/logs by stable identity, and explicitly record collector outages (`collector_outage_degraded`), broken `traceparent` headers, and orphan `CLIENT` spans as data gaps—never treating missing data as healthy (`0` errors).
2. **Request-Population SLI & Exclusions (`sli.py`)**: Compute edge SLI over eligible `gateway-edge` requests with three toggleable exclusions (`exclude_canary`, `exclude_mesh_rate_limited`, `exclude_retries`), reporting exclusion overlaps and counterfactual impacts. Track canary and rate-limit health separately.
3. **72h Counter Math & Paired Windows (`slo_72h.py`)**: Segment cumulative 1-minute counters across counter resets and preserve `None` scrape gaps; compute both Occurrences and Timeslices SLIs alongside latency SLIs; trigger the 4-tier burn-rate ladder (`1h/5m @ 14.4x`, `6h/30m @ 6.0x`, `24h/2h @ 3.0x`, `72h/6h @ 1.0x`) only when **both** long and short windows satisfy the threshold (`tests/test_r7_r8.py`, `tests/test_sli.py`).

## Consequences
- **Positive**: Prevents false pages from short 5m spikes (Scenario A) and canary/rate-limit noise (Scenarios B, C, D), and lets threshold/exclusion changes in `config/slo.yaml` recompute deterministically from stored observations.
- **Trade-off**: Short datasets or sparse scrape series yield `unknown` / insufficient-data states rather than extrapolated percentages.
