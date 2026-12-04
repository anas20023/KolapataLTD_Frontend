# CHA-BAGAN OPS AI — root agent instructions

Read CONTEXT.md, shared/API_CONTRACT.md, shared/ACCEPTANCE.md and CLOUD.md. Follow frontend/AGENTS.md or backend/AGENTS.md based on assigned scope. The challenge statement is authoritative; Part II supersedes Part I. Use official fixtures when available. Verify competition rules on permitted AI assistance.

## Non-negotiable constraints
- No hard-coded scenario decisions, fabricated evidence or fake working controls.
- Keep domain framework-independent and AI untrusted; deterministic guardrails and human authorization are mandatory.
- Never operate real production services, expose secrets, or publish externally.
- Do not overwrite existing source, lockfiles or unrelated work without inspecting it. No destructive commands without explicit permission.
- Run tests and record actual failures; do not claim complete compliance without evidence.
- Backend owns shared OpenAPI; frontend consumes it. Coordinate contract changes in shared/HANDOFF.md.
- Scope each session to one phase and consult progress logs. Preserve earlier incident history.

Read only the relevant phase document plus the shared context to avoid unnecessary context consumption. The README files are full reference guides, not alternative requirements. If conflicting instructions occur, record the discrepancy and follow the official spec and frozen shared contract.
