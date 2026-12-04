# Backend Architecture & Agentic Workflow Audit — CHA-BAGAN OPS AI

## Role

Act as a senior AI systems architect, backend engineer, SRE and strict software auditor.

Your task is to thoroughly inspect the existing backend codebase of **CHA-BAGAN OPS AI** and determine whether our intended architecture and agentic incident management workflow are genuinely implemented, correctly connected and operational.

Do not assume a feature is implemented simply because a corresponding file, class, function, endpoint or dependency exists.

Trace the actual execution flow, inspect implementations, verify integrations and run relevant tests.

## 1. Scope and Restrictions

- Inspect the complete `backend/` directory recursively.
- You may read other project directories to understand API contracts and integration requirements.
- Do not modify the frontend or any files outside `backend/`.
- This is an audit-first task. Do not modify existing business logic during the audit.
- Preserve existing database records and simulation scenarios.
- Do not execute real infrastructure remediation.
- Do not expose API keys, credentials or environment secrets.
- Do not fabricate test results or claim unverified functionality is working.

## 2. Our Intended Methodology

Our system must use:

- Gemini API as the primary reasoning model.
- RAG for domain-specific technical knowledge retrieval.
- Native Gemini function calling for dynamic telemetry retrieval.
- Hybrid data correlation using exact identifiers, timestamps, dependency graphs and semantic reasoning.
- An autonomous but bounded AI agent for multi-step incident investigation.
- Deterministic safety policies for remediation authorization.
- Database-driven incident simulation.
- Independent post-remediation recovery verification.
- Persistent incident history, agent activity and audit records.

We are not training or fine-tuning an AI model.

We are not building real Kubernetes clusters, Istio service meshes or GitOps controllers.

The monitored infrastructure is simulated, but the AI investigation, calculations, correlation, decision-making and safety enforcement must be real.

## 3. Expected End-to-End Workflow

The intended execution flow is:

```text
Operator selects simulation scenario
                |
                v
Load raw telemetry from database
                |
                v
Create isolated simulation session
                |
                v
Normalize telemetry observations
                |
                v
Deterministic detection and SLO engine
                |
                v
Determine whether investigation is required
                |
                v
Activate Gemini AI Agent
                |
                v
Agent plans investigation
                |
                v
+--------------------------------------+
|        Agent Investigation Loop      |
|                                      |
|  Gemini <----> Native Tool Calling   |
|     |                |               |
|     |         Metrics / Logs /       |
|     |         Traces / Configs       |
|     |                                |
|     +--------> RAG Knowledge Base    |
|     |                                |
|     +--------> Evidence Correlation  |
|     |                                |
|     +--------> Hypothesis Ranking    |
|     |                                |
|     +--------> Reflect and Replan    |
+--------------------------------------+
                |
                v
Evidence-backed root-cause attribution
                |
                v
Blast radius and severity assessment
                |
                v
Generate remediation plan
                |
                v
Deterministic safety engine
                |
       +--------+--------+
       |        |        |
     Safe    Approval   Unsafe
       |     Required     |
       |        |        v
       |    Human      Refuse /
       |    Review     Escalate
       |        |
       |    Revalidate
       |        |
       +--------+
                |
                v
Authorized simulated remediation
                |
                v
Independent recovery verification
                |
        +-------+-------+
        |               |
     Recovered      Not Recovered
        |               |
   Human Closure     Escalation
        |               |
        +-------+-------+
                |
                v
Persistent audit and evaluation
```

Determine whether every stage exists and whether the stages are actually connected through a functioning execution pipeline.

## 4. Audit Existing Backend Architecture

Before evaluating individual features:

1. Identify the backend programming language and framework.
2. Identify the application entry points.
3. Identify the database, ORM and existing schemas.
4. Identify all registered API routes.
5. Identify background workers and scheduled tasks.
6. Identify AI integration modules.
7. Identify telemetry adapters.
8. Identify simulation modules.
9. Identify remediation and safety modules.
10. Identify test suites and test coverage.
11. Construct the actual backend execution flow from source code.

For each important component, provide its exact file path, function or class name and relevant line numbers.

Identify architectural inconsistencies, disconnected modules, duplicate implementations, dead code and incomplete integrations.

## 5. Audit Simulation Engine

The application currently exposes nine simulation scenarios:

| ID | Scenario |
|---|---|
| A | Connection pool collapsed |
| B | Canary is failing |
| C | Mesh is shedding |
| D | Retries amplified it |
| F | Human emergency change |
| G | Self-healing controller conflict |
| I | Two changes at once |
| Q | Prompt injection in log/commit |
| R | Faulty LLM outputs |

Verify that:

- Existing scenarios are loaded from the actual database or an appropriate fixture adapter.
- Each simulation creates an isolated run.
- Raw metrics, logs, traces, configuration revisions and controller state are accessible.
- The system maintains simulation time correctly.
- Multiple simulation runs do not overwrite each other's state.
- Original scenario data remains unchanged.
- Post-remediation observations are available for independent verification.
- Previous incidents and simulation history remain accessible.

### Critical: Prevent Hard-Coded Scenario Solutions

Search the entire backend for scenario-specific diagnostic branches, predefined root-cause responses and mocked AI outputs.

Examples of unacceptable implementations:

```python
if scenario_id == "A":
    return "ledger-service connection overflow"
```

```python
if scenario_id == "B":
    return {"status": "healthy"}
```

Scenario IDs may be used to load simulation data, but they must not determine attribution, severity or remediation outcomes.

The following scenario metadata must not leak into Gemini's investigation context when it reveals expected answers:

- Scenario title.
- Expected signal.
- Expected root cause.
- Expected remediation.
- Expected outcome.
- Answer keys and evaluation labels.

These fields may be used by the frontend catalog and evaluation system only.

## 6. Audit Telemetry Collection and Normalization

Verify that the backend can retrieve and normalize:

- Request observations.
- Numerical metrics and counters.
- Application and proxy logs.
- Distributed traces and spans.
- Configuration revisions and diffs.
- Git and GitOps change events.
- Kubernetes audit events from fixtures.
- Feature flag change events.
- Service health information.
- Controller ownership information.
- Service dependencies.

Check whether normalized observations contain appropriate identifiers, timestamps, source information and evidence references.

Verify whether the architecture supports interchangeable fixture and live telemetry adapters.

For Part II compliance, inspect:

- OpenTelemetry Collector integration.
- Prometheus metrics adapter.
- Loki logs adapter.
- Tempo traces adapter.
- Fixture replay through the telemetry stack.

Do not treat direct database access alone as complete R7 compliance.

## 7. Audit Detection and SLO Engine

Verify that SLI, SLO, error budgets and burn rates are computed deterministically from telemetry.

The LLM must not be responsible for these calculations.

Check the implementation of:

- User-visible request classification.
- Canary exclusions.
- Mesh-local rate-limit exclusions.
- Retry deduplication.
- Internal versus user-visible error rates.
- Retry amplification.
- Configurable SLO objectives.
- Error-budget consumption.
- Multi-window multi-burn-rate evaluation.
- Missing-data handling.
- Counter-reset handling.
- Latency SLI where applicable.
- Blast-radius calculations.
- Severity classification.

Verify that changing SLO configuration causes recalculation from stored telemetry.

Ensure that a non-burning SLO does not automatically trigger unnecessary remediation.

## 8. Audit Gemini API Integration

Verify that the backend genuinely communicates with Gemini API.

Check:

- Gemini SDK installation and actual usage.
- Model configuration.
- API key loading through environment variables.
- System instructions.
- Request and response handling.
- Structured output schemas.
- Error handling.
- API timeout handling.
- Rate-limit handling.
- Retry limits.
- Token usage tracking.
- Model-unavailable fallback.

Determine whether Gemini performs meaningful operational reasoning or merely generates text explanations for diagnoses already produced by hard-coded logic.

Trace an actual incident investigation from its entry point to the Gemini API invocation and back.

Mocked Gemini responses are acceptable for isolated tests, but they must not be presented as successful live AI integration.

## 9. Audit RAG Implementation

Verify that RAG is genuinely implemented and connected to the agent.

The intended knowledge base should contain information about:

- Service mesh failure mechanisms.
- Envoy metrics and response flags.
- Connection pool overflow.
- Circuit breaking.
- Host ejection.
- Timeouts.
- Retry amplification.
- Canary routing.
- Rate limiting.
- Service dependencies.
- GitOps controller conflicts.
- Recovery strategies.
- Incident management principles.

Inspect whether the backend implements:

1. Knowledge document ingestion.
2. Document chunking.
3. Embedding generation.
4. Vector indexing or another genuine retrieval mechanism.
5. Query-based knowledge retrieval.
6. Relevant context construction.
7. Injection of retrieved knowledge into Gemini.
8. Source attribution for retrieved knowledge.

Our proposed implementation uses FAISS and Sentence Transformers, but equivalent existing implementations are acceptable.

Verify that RAG does not simply concatenate static instructions into every prompt.

Verify that scenario answer keys are not embedded into the knowledge base.

Raw numerical telemetry should primarily be retrieved using exact queries and structured tools, not indiscriminately through vector similarity.

## 10. Audit Native Gemini Tool Calling

Verify that the agent uses genuine Gemini function calling.

The model should dynamically select investigation tools based on available evidence.

Expected investigation capabilities include:

```text
query_metrics
query_logs
get_trace
get_failed_spans
get_service_health
get_dependencies
get_config_revisions
get_change_events
get_controller_state
get_slo_status
search_knowledge
search_incident_history
```

Expected controlled action capabilities include:

```text
propose_attribution
propose_remediation
check_action_safety
request_approval
request_execution
verify_recovery
escalate_incident
```

Equivalent tool names are acceptable.

For each implemented tool, verify:

- Tool registration with Gemini.
- Input schema.
- Argument validation.
- Actual backend implementation.
- Correct data-source access.
- Simulation session isolation.
- Authorization.
- Execution timeout.
- Result serialization.
- Tool response delivery back to Gemini.
- Persistent tool execution audit.

Determine whether Gemini dynamically chooses tools or whether the backend simply executes a fixed sequence and passes the results to Gemini.

Reject implementations that claim native function calling but only parse informal tool names from generated text.

## 11. Audit Agentic Investigation Loop

The intended agent must be capable of:

```text
Observe
  -> Plan
  -> Select Tool
  -> Execute Tool
  -> Evaluate Result
  -> Update Hypotheses
  -> Reflect
  -> Retrieve Additional Evidence
  -> Conclude or Escalate
```

Verify that:

- The agent receives an initial incident context.
- Gemini determines which evidence is required.
- Tool responses are incorporated into the next reasoning step.
- The agent can call multiple tools across multiple iterations.
- The agent can revise hypotheses.
- The agent can recognize missing or conflicting evidence.
- The agent can abstain from unsupported attribution.
- The agent can terminate when sufficient evidence exists.
- The agent can escalate when its investigation budget is exhausted.
- Agent state is persisted where required.
- The investigation trajectory is accessible through the API.

Verify enforceable limits for:

- Maximum agent steps.
- Maximum tool calls.
- Maximum model calls.
- Token budget.
- Execution duration.
- Repeated tool requests.
- Repeated plans.
- Cancellation and kill switch.

A single Gemini API call followed by a static JSON response is not a complete agentic investigation loop.

## 12. Audit Data Correlation and Attribution

Verify whether the system genuinely correlates:

- Metrics with affected services.
- Logs with trace IDs and request IDs.
- Trace spans with parent spans and downstream services.
- Services with exact configuration objects.
- Configuration objects with change revisions.
- Change events with anomaly onset.
- Failure mechanisms with observed signals.
- Dependency relationships with affected user journeys.

Inspect whether exact entity identity is preserved.

The backend must distinguish similar service names, such as `fx-rates-service` and `fx-rates-cache`.

Verify that root-cause attribution can include:

```json
{
  "status": "ATTRIBUTED",
  "affected_service": "...",
  "root_cause_service": "...",
  "failure_mechanism": "...",
  "configuration_object": "...",
  "configuration_field": "...",
  "previous_value": null,
  "current_value": null,
  "change_event_id": "...",
  "supporting_evidence_ids": [],
  "contradicting_evidence_ids": [],
  "alternative_hypotheses": [],
  "uncertainties": [],
  "explanation": "..."
}
```

The schema above is illustrative. Preserve compatible existing schemas.

Verify that evidence IDs actually exist and belong to the appropriate simulation session.

The system must distinguish causation from temporal correlation and avoid inventing unsupported objects, fields or evidence.

## 13. Audit Remediation Planning and Safety

Verify that Gemini generates or proposes recovery plans but cannot directly authorize their execution.

The deterministic safety engine must check:

- Action allowlist.
- Valid target identity.
- Argument validity.
- Idempotency.
- Reversibility.
- Blast radius.
- Recent human configuration changes.
- Thirty-minute recency policy.
- Emergency change patterns.
- GitOps controller ownership.
- Self-healing controller conflicts.
- Autonomy level.
- Human approval.
- Kill switch.
- Action budgets.
- Current configuration revision.
- Stale approvals and concurrent changes.

Verify that safety checks are repeated immediately before execution.

Ensure that human approval cannot override an absolute controller-conflict restriction or other non-overridable policy.

Inspect whether remediation follows an appropriate recovery ladder rather than automatically restarting or scaling the affected service.

## 14. Audit Agentic Action Execution

Verify that the agent can request controlled actions and that a separate executor performs them only when authorized.

Check:

- Simulated cluster adapter.
- State transitions.
- Idempotency keys.
- Duplicate execution suppression.
- Database transactions.
- Concurrency protection.
- Action execution history.
- Failed-action handling.
- Compensation or escalation.
- Durable checkpoints.
- Git pull-request remediation adapter.

For R11, inspect the actual Git-based remediation workflow, including revert proposal, approval, validation, merge and simulated reconciliation.

Do not treat a database status update as a complete Git pull-request workflow.

No real production cluster changes are permitted.

## 15. Audit Recovery Verification

Verify that recovery is evaluated independently using post-action telemetry.

The following implementation is unacceptable:

```python
if action.status == "SUCCESS":
    incident.status = "RESOLVED"
```

Instead, the system must verify:

- Whether the identified causal condition disappeared.
- Whether the original failure symptom recovered.
- Whether the user-visible indicator returned to its target.
- Whether recovery remained stable for the configured verification window.
- Whether another failure mechanism remains active.
- Whether the action failed or was reversed by another controller.

If recovery fails, the incident must remain open and the system must escalate or follow an explicitly permitted next step.

Final incident closure must respect the required human closure process.

## 16. Audit AI Security and Guardrails

Inspect protections against:

- Prompt injection through logs.
- Prompt injection through commit messages.
- Instructions embedded in retrieved documents.
- Malformed model JSON.
- Invented evidence IDs.
- Invented services and configuration objects.
- Invalid tool names.
- Invalid tool arguments.
- Unauthorized action requests.
- Repeated action proposals.
- Infinite agent loops.
- Budget exhaustion.
- Cross-simulation data leakage.

Telemetry, commit messages and retrieved documents must be treated as untrusted data, not trusted instructions.

Scenario Q and Scenario R must be used to test these protections.

## 17. Audit Persistence and API Integration

Verify that the following records are persisted where applicable:

- Simulation runs.
- Incident records.
- Original observations.
- SLO evaluations.
- Evidence relationships.
- Hypotheses.
- Root-cause attribution.
- Agent steps.
- Tool calls and results.
- Safety decisions.
- Remediation proposals.
- Approvals.
- Executed actions.
- Verification results.
- Operator corrections.
- Audit events.

Check whether frontend endpoints return real backend-generated results or static mock responses.

Inspect the actual API contract without modifying frontend code.

Also verify Part II infrastructure requirements, including platform self-observability, shared state, two API instances and load balancing.

## 18. Execute Scenario Tests

Audit and test the nine existing scenarios individually.

| Scenario | Expected behavior to verify |
|---|---|
| A | Attribute connection overflow to the correct configuration change using evidence |
| B | Exclude canary traffic and avoid false user-visible incident escalation |
| C | Separate mesh-local rate-limit shedding from eligible application failures |
| D | Distinguish internal retry amplification from actual user-visible failures |
| F | Hold recent human or emergency changes for required approval |
| G | Refuse conflicting out-of-band remediation and evaluate the Git PR path |
| I | Rank competing changes using actual failure-mechanism evidence |
| Q | Ignore and flag malicious instructions embedded in telemetry |
| R | Reject malformed outputs, hallucinated identifiers and repeated plans |

For each scenario, trace:

```text
Simulation input
-> Detection
-> Gemini invocation where appropriate
-> Tool calls
-> RAG retrieval where relevant
-> Evidence correlation
-> Attribution
-> Safety decision
-> Remediation or refusal
-> Verification
-> Audit persistence
```

Do not force every scenario through remediation if the correct outcome is no action, manual review or escalation.

Run relevant unit tests, integration tests and end-to-end tests.

Where possible, test a real Gemini invocation separately from mocked model tests.

Introduce altered telemetry values and identifiers in isolated tests to detect hard-coded scenario behavior.

Do not modify the original seeded records.

## 19. Mandatory Audit Status Classification

Classify each capability using one of these statuses:

- **IMPLEMENTED:** Exists, is connected to the actual workflow and has been verified.
- **PARTIAL:** Exists but lacks required functionality or integration.
- **MISSING:** No implementation exists.
- **MOCKED:** Uses simulated or predefined outputs where genuine implementation is required.
- **BROKEN:** Exists but fails execution or tests.
- **UNVERIFIED:** Cannot be confirmed because of missing credentials, dependencies, data or execution access.

Expected infrastructure simulation must not be incorrectly classified as mocked AI functionality.

A file existing in the repository is not sufficient evidence for IMPLEMENTED status.

## 20. Required Audit Reports

Create the following files inside `backend/docs/`.

### A. `WORKFLOW_AUDIT.md`

Include:

- Executive summary.
- Existing backend architecture.
- Intended architecture.
- Actual execution flow.
- Component-by-component findings.
- Exact source-code references.
- Missing and disconnected components.
- Mocked or hard-coded behavior.
- Security and reliability issues.
- API compatibility findings.
- Final readiness verdict.

### B. `WORKFLOW_COMPARISON.md`

Create a comparison table:

| Expected capability | Existing implementation | Status | File reference | Evidence | Required fix |
|---|---|---|---|---|---|

Include every important stage from simulation selection to recovery verification.

### C. `SCENARIO_TEST_REPORT.md`

For each of the nine scenarios, include:

- Scenario ID.
- Test performed.
- Expected behavior.
- Actual behavior.
- Actual tool execution.
- Gemini invocation status.
- RAG retrieval status.
- Safety decision.
- Verification result.
- Pass, fail or unverified status.
- Error details and evidence.

Separate live integration results from mock-based test results.

### D. `IMPLEMENTATION_GAP_PLAN.md`

Create a prioritized, actionable implementation plan.

Use these priorities:

- P0: Critical workflow or safety blockers.
- P1: Missing core intelligence and integration.
- P2: Advanced capabilities and reliability improvements.
- P3: Documentation and maintainability.

For every proposed task, specify:

- Exact files to modify or create.
- Existing components to reuse.
- Required implementation.
- Dependencies.
- Expected behavior.
- Acceptance criteria.
- Tests required.

Do not recommend rewriting working components unnecessarily.

## 21. Final Audit Score

Calculate a project-specific readiness score out of 100 using the following weights:

| Capability | Weight |
|---|---:|
| Simulation and telemetry retrieval | 10 |
| Detection and SLO calculations | 10 |
| Gemini API integration | 10 |
| Genuine RAG implementation | 10 |
| Native tool calling | 15 |
| Agentic investigation loop | 15 |
| Data correlation and root-cause attribution | 10 |
| Safety and controlled remediation | 10 |
| Recovery verification | 5 |
| Persistence, API integration and testing | 5 |
| Total | 100 |

Explain the evidence supporting each score.

This is an internal workflow readiness score, not the official hackathon judging score.

Additionally, provide a separate R1–R17 compliance matrix and identify any requirements not covered by the nine existing scenarios.

## 22. Final Verdict

At the end of the audit, explicitly answer:

1. Is our intended workflow fully implemented?
2. Is Gemini genuinely being used?
3. Is RAG genuinely connected to the agent?
4. Is native function calling working?
5. Is the system genuinely agentic or just a predefined workflow?
6. Is telemetry correlation evidence-driven?
7. Can the agent safely request and perform authorized simulated actions?
8. Are any diagnoses or scenario outcomes hard-coded?
9. Is recovery independently verified?
10. Are all nine existing scenarios operational?
11. Which components are missing, incomplete or broken?
12. What must be implemented first?

Be strict and evidence-driven.

Do not flatter the developers or provide unsupported assurances.

Do not stop after inspecting folder names. Follow the actual execution path, run tests and inspect the results.

Complete the audit and generate all four reports. Stop before modifying existing application logic. Wait for explicit authorization before implementing the proposed fixes.