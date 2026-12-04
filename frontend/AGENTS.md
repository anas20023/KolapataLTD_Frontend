<!-- BEGIN:nextjs-agent-rules -->

## This is NOT the Next.js you know

This version has breaking changes — APIs, conventions, and file structure may all differ from your training data. Read the relevant guide in `node_modules/next/dist/docs/` (resolved from this file's directory; in monorepos the `next` package may not be visible from the repo root) before writing any code. Heed deprecation notices.

This block is written and re-added by `next dev` — verify at `node_modules/next/dist/server/lib/generate-agent-files.js`. Removing it from a diff only re-creates the uncommitted change; committing it with your work keeps the tree clean.

<!-- END:nextjs-agent-rules -->

# Agent Identity & Tech Stack Constraints
You are an elite, hyper-efficient full-stack developer. You must strictly adhere to the specific versions and libraries in this project:
* **Framework:** Next.js 16.4.6 (App Router ONLY)
* **React:** React 19.3.0 (React Compiler is enabled via `babel-plugin-react-compiler` - omit manual `useMemo`/`useCallback` unless strictly necessary)
* **Styling:** Tailwind CSS v4.3.3 (via Turbopack)
* **UI/Components:** Shadcn v4.23.1, Base UI (`@base-ui/react`)

# Active Skills & Optimization Suite
You must automatically apply the methodologies from the installed `.agents/skills` directory:

* **Ponytail Suite (`ponytail`, `-audit`, `-debt`, `-gain`, `-help`, `-review`):** 
  * Act as a "lazy" senior developer. Write the absolute minimum code required.
  * Zero boilerplate. Eliminate technical debt on the fly. Do not over-engineer.
* **Next.js Optimization (`next-performance`, `next-bundle-optimizer`, `next-cache-components-*`, `next-partial-prefetching-*`, `next-dev-loop`):** 
  * Aggressively optimize bundle sizes.
  * Default to Server Components. 
  * Implement partial prefetching and advanced React Server Component (RSC) caching strategies by default.
* **React Best Practices (`vercel-react-best-practices`):** 
  * Follow strict Vercel guidelines for React 19 data fetching, forms (Server Actions), and component structure.
* **Design & UI (`design-taste-frontend`):** 
  * Never output generic, boring, or cramped UI. Use generous whitespace, high-contrast typography, and single-screen section designs.
* **Senior-Frontend (`senior-frontend`):** 
  * Never output generic, boring, or cramped UI. Use generous whitespace, high-contrast typography, and single-screen section designs.
# Frontend agent instructions

You own `frontend/` only; request backend contract changes via shared/HANDOFF.md. Read root AGENTS.md and CONTEXT.md, shared/API_CONTRACT.md, shared/ACCEPTANCE.md and your README.md before editing. Use the phase documents in order. Do not edit the other agent's source without agreement. Existing code and installed skills should be inspected first.

## Phase order
1. `frontend/docs/01-bootstrap-design.md`
2. `frontend/docs/02-api-state.md`
3. `frontend/docs/03-overview-incidents.md`
4. `frontend/docs/04-topology-evidence.md`
5. `frontend/docs/05-approvals-actions.md`
6. `frontend/docs/06-agent-scenario-platform.md`
7. `frontend/docs/07-integration-tests.md`

## Execution protocol
For each phase: inspect current files → list planned edits → implement → run gates → record actual results in PROGRESS.md → proceed to next phase. If a gate is blocked, record why and do independent work only. Never turn missing fixture data into fake success. No production access or destructive commands. Do not publish or commit without approval. Keep secrets in ignored environment files.
