# Frontend phase 01 — Bootstrap Design

## Goal
Initialize Next.js and design system.

## Before editing
Read `AGENTS.md`, `CONTEXT.md`, `shared/API_CONTRACT.md` and `frontend/AGENTS.md` from repository root. Read the previous phase's evidence in `frontend/PROGRESS.md`. Inspect existing files before creating anything. Paths below are relative to repository root; adapt only with a recorded reason. Do not overwrite working code or claim tests not run.

## Files to implement or update
`frontend/package.json`, `frontend/src/app/{layout.tsx,globals.css}`, `frontend/src/components/{ui,shell}/`, `frontend/src/lib/`, `frontend/.env.example`.

## Ordered execution
1. Inspect repository and existing Next.js setup; if absent scaffold outside nonempty frontend folder then merge without overwriting docs.
2. Install selected libraries and shadcn components.
3. Build theme provider, QueryClient provider, navigation shell and responsive layouts.
4. Add loading/error/empty components and date formatting.

## Detailed implementation specification
## 2. Stack and setup
Next.js App Router, TypeScript strict, Tailwind, shadcn/ui, Lucide, TanStack Query/Table, Zustand (UI only), React Flow, Recharts, React Hook Form, Zod, Vitest, Playwright. Use existing project versions and configured AI skills; do not replace working scaffolding. For a new project:

```bash
npx create-next-app@latest frontend --typescript --tailwind --eslint --app --src-dir
cd frontend
npx shadcn@latest init
npm install @tanstack/react-query @tanstack/react-table zustand @xyflow/react recharts lucide-react react-hook-form zod @hookform/resolvers
npm install -D vitest @testing-library/react @testing-library/jest-dom @playwright/test
npx shadcn@latest add button card badge table tabs dialog sheet select input textarea tooltip alert skeleton dropdown-menu separator scroll-area switch progress
```
Pin tested versions in lockfile. Set `NEXT_PUBLIC_API_BASE_URL=http://localhost:8080/api/v1` in `.env.local`. No model or DB secrets in client. Backend guide defines proposed endpoints. Generate TS types from FastAPI `/openapi.json` (e.g. openapi-typescript); align generated types before integration. Use same-origin reverse proxy if convenient; otherwise configure CORS explicitly.

## 3. Structure
```text
src/
  app/
    layout.tsx
    (console)/layout.tsx
    (console)/page.tsx
    (console)/incidents/page.tsx
    (console)/incidents/[id]/page.tsx
    (console)/services/page.tsx
    (console)/services/[id]/page.tsx
    (console)/topology/page.tsx
    (console)/evidence/page.tsx
    (console)/changes/page.tsx
    (console)/approvals/page.tsx
    (console)/agent/page.tsx
    (console)/audit/page.tsx
    (console)/scenarios/page.tsx
    (console)/platform/page.tsx
    (console)/settings/page.tsx
  components/ui/             # shadcn primitives
  components/shell/          # sidebar, command bar, status strip
  features/{slo,incidents,evidence,topology,approvals,agent,audit,scenarios,platform}/
  lib/{api,query-client,format,permissions,events}.ts
  types/api.generated.ts
  stores/ui.ts
  tests/
```
Keep route components small; place domain-specific presentation in features. Server components for shell/static content; client components for graphs, forms and interactive views. No backend policy reimplementation. Use CSS tokens and accessible primitives.

## 4. Visual design
Professional SRE incident console, compact rather than marketing style. Dark default with light toggle; neutral slate surfaces, thin borders, restrained red (critical), amber (review), green (verified), blue (information). Never rely on color alone. Desktop sidebar ~240px, top bar showing demo mode, operator, active autonomy level, kill switch, connection health and BST clock. Collapse sidebar into sheet on small screens. Use consistent tabular number styling, explicit units, meaningful empty/loading/error states. Tables may scroll horizontally on mobile; charts have text equivalents. All controls keyboard accessible, visible focus and accessible names. Do not decorate with stock images or huge gradients.

## Acceptance gate
Build and typecheck succeed; shell works at desktop/mobile; light/dark and keyboard navigation verified.

## Handoff
Update `frontend/PROGRESS.md` with changed files, commands and actual outputs, requirement coverage, known gaps and next phase. Commit only if requested. Do not advance if a required gate failed; record the blocker and continue only independent work.
