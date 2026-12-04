# SLO Exclusions, Error Budgets, and Paired Burn Windows

## Eligible Request Population & Exclusions
- **Edge-Path Contract**: User-facing availability SLO applies to eligible `gateway-edge` traffic. Track off-path async services (`settlement-service`, `notification-service`, `fx-rates-cache`) separately via internal metrics.
- **Standard Exclusions**:
  1. **Active Canary Traffic** (`is_canary=true`): Tracked separately as canary health so canary regressions do not distort stable baseline SLO unless canary promotes to production traffic.
  2. **Mesh Local Rate-Limit Rejects** (`mesh_rejected=true` / `RL` `429`): Reported separately as shed rate.
  3. **Client Retry Attempts** (`attempt_number > 1`): Prevent internal retry storms (`attempts_per_failed_request`, `load_amplification = total / (total - retries)`) from double-counting user-visible failures.
- **Counterfactuals**: Always compute SLI both with all exclusions enabled and with each exclusion disabled individually.

## Paired-Window Burn-Rate Ladder
- All 4 tiers require **both** the long and short window burn rates to cross threshold:
  - Tier 1 (`1h / 5m`): `14.4x` (page)
  - Tier 2 (`6h / 30m`): `6.0x` (page)
  - Tier 3 (`24h / 2h`): `3.0x` (ticket/page per policy)
  - Tier 4 (`72h / 6h`): `1.0x` (slow burn)
- A single 5-minute spike (`142x`) with a clean 55-minute preceding baseline yields `~11.8x` over 1h, staying below `14.4x`.
- Handle Prometheus counter resets by segmenting positive increments and never interpolate across `null` scrape gaps as zero errors.
