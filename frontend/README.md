# CHA-BAGAN OPS AI — Frontend Setup & Run Guide

Next.js `16.4.6` (App Router) + React `19.3` + Tailwind CSS `v4` operations console for Kolapata Pay, backed by live FastAPI `/api/v1/*` endpoints and **PostgreSQL + Prisma 7 + Better Auth**.

---

## 1. Prerequisites

- **Node.js** `v24+` and `npm`
- **PostgreSQL** database (shared or dedicated) for Better Auth (`user`, `session`, `account`, `verification`)
- **Running Backend API** on `http://127.0.0.1:8000` (see [../backend/README.md](../backend/README.md))

---

## 2. Environment Configuration (`frontend/.env`)

Create `frontend/.env` with your database, auth, and backend URLs:

```env
BASE_API__URL=http://127.0.0.1:8000
NEXT_PUBLIC_API_BASE_URL=http://localhost:8000
NEXT_PUBLIC_MOCK_MODE=false
NEXT_PUBLIC_ENABLE_SSE=false
NEXT_PUBLIC_APP_URL=http://localhost:3000

DATABASE_URL="postgresql://USER:PASSWORD@HOST:5432/DATABASE?sslmode=require"
BETTER_AUTH_SECRET="replace-with-32-char-random-secret"
BETTER_AUTH_URL="http://localhost:3000"
```

---

## 3. Installation & Database Setup

```powershell
cd frontend
npm install
npx prisma db push
npx prisma generate
```

---

## 4. Running the Frontend

### Development Mode
```powershell
cd frontend
npm run dev
```

### Production Build & Start
```powershell
cd frontend
npm run build
npm run start
```

Open [http://localhost:3000](http://localhost:3000). Unauthenticated requests redirect to `/login` (create an operator account at `/register`).

---

## 5. Verification Commands

```powershell
cd frontend
npx next typegen
npx tsc --noEmit
npm run lint
npm run build
```

---

## 6. Console Pages (Live Backend-Driven)

| Route | Purpose |
|---|---|
| `/` | Operations Overview (KPIs, Edge SLI, active alerts, recent incidents) |
| `/autonomous` | Autonomous Ops (`1 / 2 / 5 / 10 min` generator, AI creative or scenario inject, SMTP test, approvals) |
| `/incidents`, `/incidents/[id]` | Incident list & full lifecycle workspace (`L0`–`L3` attribution, 3-stage validated plans, approvals, Git remediation actions, verification, closure) |
| `/services` | Service directory & paired-window SLO counterfactuals |
| `/topology` | Interactive React Flow service-mesh graph highlighting live affected services & edges |
| `/evidence`, `/changes` | Live pre-action metrics/logs/traces and Git/GitOps/Config change revisions |
| `/approvals`, `/agent`, `/audit` | Human authorization queue, Gemini/RAG step trajectories, and audit trail |
| `/platform`, `/settings` | Backend health, `/metrics`, and Better Auth session management |
