# CHA-BAGAN OPS AI — Kolapata Pay SRE Console

Local-first SRE incident investigation, deterministic guardrail, and human-authorized remediation workspace for the fictional **Kolapata Pay** platform.

> **Current implementation status**
> - **Frontend (`frontend/`)**: Phase 01 (`01-bootstrap-design`), `design-taste-frontend` theme/typography, and **PostgreSQL + Prisma 7 + Better Auth** (Create Account, Login, protected dashboard, Session Management) are implemented. Phases `02-api-state` through `07-integration-tests` are `NOT STARTED`.
> - **Backend (`backend/`) & Infrastructure (`infra/`)**: Documentation and phase plans only; all backend phases (`01-bootstrap` through `08-learning-reliability`) are `NOT STARTED` and `infra/compose.yaml` does not exist yet.

---

## 1. Repository Map

- [AGENTS.md](./AGENTS.md), [CONTEXT.md](./CONTEXT.md), [CLOUD.md](./CLOUD.md) — Root constraints, Kolapata Pay domain context, and local/optional cloud architecture.
- [shared/](./shared/) — [API_CONTRACT.md](./shared/API_CONTRACT.md), [ACCEPTANCE.md](./shared/ACCEPTANCE.md), and [HANDOFF.md](./shared/HANDOFF.md).
- [frontend/](./frontend/) — Next.js `16.4.6` (App Router) + React `19.3.0` + Tailwind CSS `v4.3.3` + shadcn (`@base-ui/react`) + Prisma `7.10.1` + Better Auth (`1.7.29`). See [frontend/devrules.md](./frontend/devrules.md), [frontend/changelog.md](./frontend/changelog.md), and [frontend/PROGRESS.md](./frontend/PROGRESS.md).
- [backend/](./backend/) — Backend specifications ([backend/AGENTS.md](./backend/AGENTS.md), [backend/README.md](./backend/README.md), [backend/PROGRESS.md](./backend/PROGRESS.md), phases `01`–`08`).

---

## 2. Setup Instructions (Frontend)

### Prerequisites
- **Node.js** `v24+` (tested on `v24.12.0`) and `npm`
- **PostgreSQL** database (local PostgreSQL or Prisma Postgres) for Better Auth user/session persistence

### Environment & Database Setup
1. Move into `frontend/` and install dependencies:
   ```powershell
   cd frontend
   npm install
   ```
2. Create `frontend/.env` from `frontend/.env.example`:
   ```env
   NEXT_PUBLIC_API_BASE_URL=http://localhost:8080/api/v1
   NEXT_PUBLIC_MOCK_MODE=false
   NEXT_PUBLIC_APP_URL=http://localhost:3000

   DATABASE_URL="postgresql://USER:PASSWORD@HOST:PORT/DATABASE?sslmode=require"
   BETTER_AUTH_SECRET="replace-with-32-char-random-secret"
   BETTER_AUTH_URL="http://localhost:3000"
   ```
3. Push the Better Auth Prisma schema (`user`, `session`, `account`, `verification`) to PostgreSQL and generate the Prisma client:
   ```powershell
   npx prisma db push
   npx prisma generate
   ```
   > `frontend/prisma.config.ts` imports `"dotenv/config"` so Prisma CLI reads `DATABASE_URL` from `frontend/.env`.

---

## 3. Startup & Verification Commands

### Frontend (`frontend/`)
| Purpose | Command |
|---|---|
| Start dev server (`http://localhost:3000`) | `npm run dev` |
| Regenerate Next.js route types | `npx next typegen` |
| TypeScript check | `npx tsc --noEmit` |
| ESLint | `npm run lint` |
| Production build | `npm run build` |
| Serve production build | `npm run start` |

### Backend & Telemetry Stack (Planned — Not Yet Implemented)
`backend/src/ops` and `infra/compose.yaml` have not been created yet. Planned local startup commands and services (`postgres`, `migrate`, `api-1`, `api-2`, `worker`, `haproxy`, `collector`, `prometheus`, `loki`, `tempo`) are documented in [CLOUD.md](./CLOUD.md) and [backend/README.md](./backend/README.md).

---

## 4. Demo Roles & Authentication

- **Current Frontend Auth (Implemented)**:
  - Uses **Better Auth** backed by **PostgreSQL + Prisma ORM** (`frontend/src/lib/auth.ts`).
  - Operators create an account at `/register`, sign in at `/login`, and manage/revoke active sessions at `/settings` (or via the top-bar account menu).
  - All `(console)` routes (`/`, `/incidents`, `/services`, `/topology`, `/evidence`, `/changes`, `/approvals`, `/agent`, `/audit`, `/scenarios`, `/platform`, `/settings`) are protected server-side by `AuthGuard` (`frontend/src/components/shell/auth-guard.tsx`) and redirect unauthenticated requests to `/login`.
- **Seeded Demo Roles (Planned — Not Yet Implemented)**:
  - Server-resolved RBAC / seeded demo role accounts referenced in [shared/API_CONTRACT.md](./shared/API_CONTRACT.md) will be wired when the backend API (`backend/docs/07-api-integration.md`) and frontend API state layer (`frontend/docs/02-api-state.md`) are implemented. Currently, any newly registered Better Auth account has standard console access without backend RBAC enforcement.

---

## 5. Data Seeding & Fixtures

- **Frontend Auth Tables**: No seed script is required; registering at `/register` writes records directly into PostgreSQL (`user`, `account`, `session`).
- **Telemetry, Incidents & Scenario Fixtures (A–R)**: No fixture files or database seed scripts exist in the repository yet. As noted in [CONTEXT.md](./CONTEXT.md), the official challenge fixture bundle (`backend/fixtures/`) is not included in this repository and must be supplied or synthesized with explicit labeling during backend phases `01`–`08`.

---

## 6. Known Limitations

1. **Backend API & Compose Stack Not Built**: None of `/api/v1/*` endpoints, OTel/Prometheus/Loki/Tempo services, or the Python worker exist yet (`backend/PROGRESS.md` is all `NOT STARTED`).
2. **Console Pages Are Placeholders Beyond Auth/Shell**: Routes `/incidents`, `/services`, `/topology`, `/evidence`, `/changes`, `/approvals`, `/agent`, `/audit`, `/scenarios`, and `/platform` currently render placeholder views pending Frontend Phases `02`–`06`.
3. **Top-Bar Operational Indicators**: The top bar badges (`API: Unbound`, `Autonomy: Supervised`, `Kill Switch: Ready`) are static placeholders until Phase `02-api-state` and Phase `05-approvals-actions` bind them to live backend endpoints and SSE `/api/v1/events`.
4. **Automated UI/E2E Tests Not Run Yet**: `vitest`, Testing Library, and `@playwright/test` are installed, but interactive browser viewport, keyboard, and E2E test suites are scheduled for Frontend Phase `07-integration-tests`.
5. **`.env` Reloads in `next dev`**: If you change `DATABASE_URL` in `frontend/.env` while `next dev` is running, `src/lib/prisma.ts` refreshes the pool on URL change, though restarting `npm run dev` is recommended after database or schema changes.
