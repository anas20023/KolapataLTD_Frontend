# Local infrastructure and optional cloud deployment

Local-first is the default; no public deployment or real cluster operations. `infra/compose.yaml` is canonical. Backend owns infrastructure.

## 3. Local deployment and initialization
Create lockfile with tested dependencies. Proposed setup:
```bash
python -m venv .venv
# activate virtual environment (Windows: .venv\\Scripts\\activate)
pip install -e '.[dev]'
docker compose -f infra/compose.yaml up -d --build
# run migrations once before API/worker startup (or via one-shot compose service)
alembic upgrade head
pytest -q
```
Compose services: postgres, migrate, api-1, api-2, worker, haproxy (host 8080), collector (OTLP 4317/4318), prometheus (9090), loki (3100), tempo (3200), optional grafana, local git server, replay tool. API replicas identical config and shared DB; no process-local locks for correctness. Worker separate, claim outbox jobs with DB locking/lease. HAProxy active readiness checks; readiness reflects critical dependencies; degraded noncritical provider outages do not unnecessarily remove all healthy instances. `/health/live`, `/health/ready`, `/platform/status`. No real cluster. Environment example: DATABASE_URL, METRICS_ADAPTER, LOGS_ADAPTER, TRACES_ADAPTER, REASONING_ADAPTER, REMEDIATION_ADAPTER, LLM_BASE_URL, LLM_MODEL, LLM_API_KEY, OTEL_EXPORTER_OTLP_ENDPOINT, GIT_BASE_URL, GIT_TOKEN, ALLOWED_ORIGINS. Secrets in ignored env; fake data only. Default simulator and fixture mode, explicit live mode. Local Git write restricted to demo repository.

## 8. Self-observability and availability (R13, R17)
Instrument every stage/tool/model call with OTel spans, structured logs and metrics; no secrets or sensitive raw payload in self-telemetry. Track HTTP rate/latency/errors, worker heartbeat, queue depth/age, action outcomes, adapter circuit states, agent budgets, instance readiness. Own SLO and external watchdog/dead-man switch. Required three firing/clearing alerts: page burn threshold (paired windows), worker stall or old queue (e.g. heartbeat missing 60s), self-healing controller reverts action (desired/live regression after action); choose explicit evaluation/recovery windows and evidence. Degraded labels for backend/LLM outages; isolate via bulkheads. Demonstrate killing one API during incident, HAProxy removes it within check interval, UI works, shared state and duplicate action suppressed. Kill worker/Collector/LLM mid-run; lease reclaim and reconciliation, no duplicated/lost effect. Record measured evidence, not claims.

## Runbook
1. Inspect Docker Compose availability and free ports; pin tested image versions.
2. Create ignored env files from examples and restrict local Git to demo repository.
3. Start database and telemetry services; inspect logs and health.
4. Run migrations as one-shot service; start API replicas and worker, then HAProxy.
5. Start Next.js and verify backend URL; replay fixture through collector.
6. Verify API failover, worker restart and Collector/LLM degraded mode.
7. Document teardown without deleting volumes by default. Never use `down -v` without explicit authorization.

Optional cloud only after local acceptance and explicit permission: private network, HTTPS/auth, managed PostgreSQL if available, secret manager, shared persistence, readiness checks and two API instances. Do not expose telemetry or Git endpoints publicly; do not claim cloud deployment completed.
