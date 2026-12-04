# C4 Architecture Diagrams — CHA-BAGAN OPS AI (Backend)

> Reflects both the current **P0–P4 Baseline** and **P5 Target Architecture** (`Gemini API + Hybrid RAG + Native Tool Calling + Simulation Isolation + Frontend Alignment`).

## Level 1: System Context Diagram

```mermaid
flowchart TB
    operator["SRE / Platform Operator (Human Approver)"]
    ui["Operator Web UI (Next.js Frontend, read-only boundary)"]
    platform["CHA-BAGAN OPS AI Backend (FastAPI + Worker)"]
    telemetry["Telemetry & Change Inputs (Fixtures, OTel Collector, Prometheus, Loki, Tempo, Git/GitOps/Audit/Flags)"]
    ragcorpus["Versioned SRE Knowledge Corpus (backend/knowledge/ - no ground truth)"]
    pg["Hosted PostgreSQL (Seeds, simulation_runs, observations, outbox, agent_runs, platform_settings, Better Auth)"]
    gemini["Google Gemini API (google-genai native function calling)"]
    otel["OpenTelemetry Self-Telemetry & Prometheus /metrics"]

    operator -->|"Reviews hypotheses, approves plans, toggles kill switch"| ui
    ui -->|"HTTPS + CORS (/api/v1/* matching frontend types, SSE /events)"| platform
    telemetry -->|"Time-scoped metrics, logs, traces, revisions"| platform
    ragcorpus -->|"Chunked hybrid BM25 + vector index"| platform
    platform -->|"Persists runs, steps, approvals, saga, outbox, settings"| pg
    platform -->|"FunctionDeclarations + tool results (untrusted data)"| gemini
    platform -->|"Spans, metrics, 3 mandatory alerts"| otel
```

---

## Level 2: Container Diagram

```mermaid
flowchart TB
    client["Operator Web UI (:3000) / API Client"]

    subgraph edge["Load Balancing Layer (infra/haproxy.cfg)"]
        haproxy["HAProxy 3.0 (:8080, roundrobin, /health/ready check)"]
    end

    subgraph app["Backend Serving & Worker Processes (infra/compose.yaml)"]
        api1["API Replica 1 (uvicorn cha_bagan.adapters.api:app :8001 + CORS)"]
        api2["API Replica 2 (uvicorn cha_bagan.adapters.api:app :8002 + CORS)"]
        worker["Outbox & Async Job Worker (python -m cha_bagan.adapters.worker)"]
    end

    subgraph core["Hexagonal Package (src/cha_bagan/)"]
        adapters["Adapters (api, api_schemas, db, reasoning/gemini+rules+fault, rag, tool_dispatcher, telemetry, git_pr, worker, seed)"]
        ports["Ports (driving.py, driven.py)"]
        domain["Domain Core (16+ framework-free Python modules: SLI, attribution, safety chain, lifecycle, guardrails, bounded loop, verification, git_saga, learning)"]
        adapters --> ports
        ports --> domain
    end

    subgraph data["Persistence, Knowledge & External Services"]
        db["Hosted PostgreSQL (alembic 0001 + 0002 + P5 0003)"]
        ragidx["Local Hybrid RAG Index (BM25 + embeddings, deterministic rebuild)"]
        gemini["Google Gemini API (GEMINI_API_KEY / GEMINI_MODEL) or Rules/Fault Adapter"]
        fixtures["Config & Simulation Data (config/slo.yaml, config/agent.yaml, fixtures/)"]
    end

    client -->|"HTTP / SSE (:8080)"| haproxy
    haproxy -->|"GET /health/ready every 2s"| api1
    haproxy -->|"GET /health/ready every 2s"| api2
    api1 --> adapters
    api2 --> adapters
    worker --> adapters
    adapters -->|"SQLAlchemy + psycopg (pool_pre_ping)"| db
    adapters -->|"search_knowledge(query, top_k)"| ragidx
    adapters -->|"Manual tool-calling loop + fallback"| gemini
    adapters -->|"Reads config & fixture telemetry <= sim_clock_utc"| fixtures
```
