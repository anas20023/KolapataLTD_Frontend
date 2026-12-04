# C4 Architecture Diagrams — CHA-BAGAN OPS AI (Backend)

## Level 1: System Context Diagram

```mermaid
flowchart TB
    operator["SRE / Platform Operator (Human Approver)"]
    ui["Operator Web UI (Next.js Frontend)"]
    platform["CHA-BAGAN OPS AI Backend (FastAPI + Worker)"]
    telemetry["Telemetry & Change Inputs (OTLP, Fixtures, Git, GitOps, K8s Audit, Flags)"]
    pg["Hosted PostgreSQL (Shared Incidents, Outbox, Heartbeats & Better Auth)"]
    llm["External LLM Provider (Optional HTTP Endpoint)"]
    otel["OpenTelemetry Self-Telemetry Exporter / Prometheus Scrape"]

    operator -->|"Reviews attribution, approves plans, toggles kill switch"| ui
    ui -->|"HTTPS / REST + SSE (/api/v1/*, /events)"| platform
    telemetry -->|"Observations, traces, logs, revisions, fixtures"| platform
    platform -->|"Reads/writes incidents, audit events, outbox, heartbeats"| pg
    platform -->|"Bounded structured reasoning + circuit breaker fallback"| llm
    platform -->|"Spans, metrics (/metrics), platform alerts"| otel
```

---

## Level 2: Container Diagram

```mermaid
flowchart TB
    client["Operator UI / API Client / Postman"]

    subgraph edge["Load Balancing Layer (infra/haproxy.cfg)"]
        haproxy["HAProxy 3.0 (:8080, roundrobin, /health/ready check)"]
    end

    subgraph app["Backend Serving & Processing (infra/compose.yaml)"]
        api1["API Replica 1 (uvicorn cha_bagan.adapters.api:app :8001)"]
        api2["API Replica 2 (uvicorn cha_bagan.adapters.api:app :8002)"]
        worker["Outbox Worker (python -m cha_bagan.adapters.worker)"]
    end

    subgraph core["Hexagonal Package (src/cha_bagan/)"]
        adapters["Adapters (api, api_schemas, db, seed, startup_checks, reasoning, worker, telemetry_meta, fixture_loader)"]
        ports["Ports (driving.py, driven.py)"]
        domain["Domain Core (16 pure Python modules: SLI, attribution, safety, lifecycle, guardrails, agent_loop, git_saga, learning)"]
        adapters --> ports
        ports --> domain
    end

    subgraph data["Persistence & External Services"]
        db["Hosted PostgreSQL (alembic 0001_initial + 0002_worker_heartbeats)"]
        llm["LlmReasoningAdapter Target / DeterministicRulesReasoningAdapter Fallback"]
        fixtures["Local YAML & Fixture Bundle (config/slo.yaml, docs/problem-statement/fixtures/)"]
    end

    client -->|"HTTP / SSE (:8080)"| haproxy
    haproxy -->|"GET /health/ready every 2s"| api1
    haproxy -->|"GET /health/ready every 2s"| api2
    api1 --> adapters
    api2 --> adapters
    worker --> adapters
    adapters -->|"SQLAlchemy + psycopg (pool_pre_ping)"| db
    adapters -->|"HTTPX + fallback"| llm
    adapters -->|"Reads config & Scenario A-R fixtures"| fixtures
```
