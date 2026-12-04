# Backend phase 01 — Bootstrap

## Goal
Establish reproducible Python project and framework-independent core.

## Before editing
Read `AGENTS.md`, `CONTEXT.md`, `shared/API_CONTRACT.md` and `backend/AGENTS.md` from repository root. Read the previous phase's evidence in `backend/PROGRESS.md`. Inspect existing files before creating anything. Paths below are relative to repository root; adapt only with a recorded reason. Do not overwrite working code or claim tests not run.

## Files to implement or update
`backend/pyproject.toml`, `backend/.env.example`, `backend/src/ops/{__init__,bootstrap}.py`, `backend/src/ops/domain/ports.py`, `backend/src/ops/api/{main,dependencies}.py`, `backend/tests/architecture/`, root `.gitignore`.

## Ordered execution
1. Inspect Python, Docker and existing packages.
2. Initialize package using src layout, install selected dependencies and dev tools.
3. Define protocol interfaces and configuration injection; implement minimal health API.
4. Write core import boundary test and startup smoke test.
5. Publish actual setup commands and versions.

## Detailed implementation specification
## 1. Objective and stack
Implement R1–R17 and A–R via Collect → Observe → Correlate → Attribute → Decide → Remediate → Verify → Learn. Use Python 3.12, FastAPI, Pydantic, SQLAlchemy/PostgreSQL/Alembic, HTTPX, asyncio, NetworkX, PyYAML, pytest, OTel SDK, Docker Compose, HAProxy, OTel Collector Contrib, Prometheus, Loki, Tempo, local Git service (e.g. Gitea). Use one structured-output LLM provider chosen based on available credentials or local compute; do not assume free credits. No heavy agent framework required. Store all timestamps UTC, display BST. Start with one vertical slice then expand; full requirements are ambitious in 24 hours.

## 2. Architecture — mandatory
```text
backend/
  pyproject.toml
  alembic/
  src/ops/
    domain/                 # stdlib-only dataclasses, enums, arithmetic, state, guards
      models.py
      slo.py
      attribution.py
      graph.py
      lifecycle.py
      safety.py
      commands.py
      events.py
      ports.py
    application/           # orchestrator, typed stages, agent and sagas
      pipeline.py
      stages/
      agent/{loop,tools,schemas,budgets,guardrails}.py
      saga.py
      projections.py
      outbox.py
      learning.py
    adapters/
      telemetry/{fixtures,prometheus,loki,tempo,normalize}.py
      changes/{git,gitops,k8s_audit,flags}.py
      reasoning/{llm,rules,faults}.py
      remediation/{simulated,git_pr}.py
      persistence/
      notification.py
      clock.py
    api/{main,routes,schemas,auth,dependencies}.py
    worker.py
    bootstrap.py
  config/{slo,policies,services,agent}.yaml
  fixtures/{baseline,corrected,advanced,agentic}/
  tests/{unit,contracts,integration,scenarios,chaos,architecture}/
infra/{compose.yaml,otel-collector.yaml,prometheus.yaml,loki.yaml,tempo.yaml,haproxy.cfg}
docs/{adr,c4,evidence}/
```
Core imports no framework, DB driver, HTTP/LLM/telemetry SDK, Git or Kubernetes library. Ports use Python Protocol/ABC and typed domain DTOs. Required driven ports: MetricsQuery, LogQuery, TraceQuery, ChangeEvent, Remediation, Reasoning, Notification, AuditStore, Clock. Driving port IncidentCommand. Add transactional repository/unit-of-work interface. Implement fixture and live adapter per telemetry query port; LLM, deterministic rules and fault Reasoning adapters; simulated and Git PR Remediation adapters. Select via config dependency injection in bootstrap. Demo swapping a port without domain changes.

Patterns: typed Pipes and Filters; composable Strategy/Specification for exclusions, budget, ladder and autonomy; safety Chain of Responsibility; State; Command/Saga with reverse compensations; Transactional Outbox; Event Sourcing/CQRS; Anti-Corruption Layer; Circuit Breaker/Bulkhead/Retry Budget per outbound adapter; domain events/Observer. Write architecture import test, contract tests per port, guard tests, event replay and chaos tests. Five ADRs: hexagonal boundary; telemetry semantics; event persistence/idempotency; GitOps conflict avoidance; guardrails outside model. Include C4 context and container diagrams.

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

## Acceptance gate
`python -m pytest` architecture and health tests pass; no adapter imports in domain; API returns health with dependency state.

## Handoff
Update `backend/PROGRESS.md` with changed files, commands and actual outputs, requirement coverage, known gaps and next phase. Commit only if requested. Do not advance if a required gate failed; record the blocker and continue only independent work.
