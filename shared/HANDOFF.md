# Cross-team handoff

Status: frozen (`shared/openapi.json`, `33` paths) — full `/api/v1` contract parity + Next.js `/api/backend` proxy verified.

| Date | Owner | Contract change / blocker | Consumer impact | Verified by |
|---|---|---|---|---|
| 2026-12-05 | Backend & Frontend | Unified `{success, data, meta, error}` `/api/v1/*` envelope, `PaginationMeta`, `ErrorCode`, `CORSMiddleware`, Alembic `0003_p5_sim_agent` (`901` incidents on hosted PostgreSQL), SQL N+1 optimization (`~166–223 ms` GETs) | Frontend (`frontend/src/lib/{api,backend-adapter}.ts` & `/api/backend/[...path]`) consumes all live UI routes (`19/19` HTTP `200`, Playwright `0` console errors) | `pytest backend\tests` (`57 passed`), `vitest` (`3 passed`), `next build` (`19/19`) |
| 2026-12-05 | Backend | Implemented remaining `API_CONTRACT.md` routes (`GET /api/v1/runs/{id}`, `POST /api/v1/runs/{id}/faults`, `PATCH /api/v1/slo/{id}`), Alembic `0004_slo_verification` (`slo_configs`, `verification_results`), dynamic `/api/v1/services` + `/api/v1/slo` observation math, persisted `_incident_detail_dto.verification`, and froze `shared/openapi.json` (`33` paths) | Full `API_CONTRACT.md` parity achieved with zero breaking changes to existing UI routes | `alembic upgrade head` (`0004_slo_verification`), `ruff check` (`0`), `pytest backend\tests` (`58 passed in 8.82s`) |

Before integration record API URL, OpenAPI revision, fixture availability, auth, migrations, expected startup commands and failed checks. Do not write credentials here.

- **API URL / Proxy**: Frontend proxies browser calls via `/api/backend/*` using `BASE_API__URL` (`NEXT_PUBLIC_MOCK_MODE=false`); local backend default is `http://127.0.0.1:8000` (OpenAPI `/openapi.json`, `v2.0.0`).
- **Fixtures & Seed**: Official fixtures in `backend/docs/problem-statement/fixtures/`; `901` incidents (`INC-001` + `900` `INC-DEMO-*`) seeded on hosted PostgreSQL.
- **Auth & Migrations**: Better Auth (`Prisma 7.10.1`) shares hosted PostgreSQL with backend Alembic (`0003_p5_sim_agent (head)`).
- **Startup Commands**: Backend `uvicorn cha_bagan.adapters.api:app --host 0.0.0.0 --port 8000` (+ optional `python -m cha_bagan.adapters.worker`); Frontend `npm run dev` on `http://localhost:3000`.
