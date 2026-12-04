# Standardized API Response Architecture & Shared Contract Proposal

> [!IMPORTANT]
> **P5 Frontend Compatibility Update (`2026-12-05`)**: Audit ([METHODOLOGY_AUDIT.md](METHODOLOGY_AUDIT.md) & [ADR-0006](adr/0006-gemini-native-tools-hybrid-rag-and-simulation-isolation.md)) verified that the frozen frontend (`frontend/src/lib/api.ts`, `frontend/src/types/api.ts`, `frontend/src/features/console/queries.ts`) consumes:
> - **List endpoints**: `{ "items": [...], "total": number, "next_cursor": string | null, "source": "mock"|"fixture"|"live"|"degraded" }`
> - **Single resources** (`/incidents/{id}`, `/topology`, `/platform/status`): unwrapped resource DTO JSON at top level
> - **Error bodies**: `{ "error": string, "message": string, "detail": string, "fields"?: Record<string, string> }`
> - **CORS**: Explicit origin (`http://localhost:3000` / `ALLOWED_ORIGINS`) with `allow_credentials=True`
>
> **Current Code vs P5 Target**: Current `adapters/api.py` (P0–P4) implements `{ "success", "data", "meta", "error" }` below. Because `frontend/` cannot be modified under backend scope, **P5 aligns `/api/v1/*` directly with `frontend/src/types/api.ts`** (and updates `tests/test_api.py` + Postman accordingly). The specification below remains as P0–P4 baseline documentation.

> **Scope Note**: Drafted in `backend/docs/` for cross-team review and synchronization into `shared/API_CONTRACT.md`, `shared/ACCEPTANCE.md`, and `shared/HANDOFF.md` before modifying live client or server contracts.  
> **Status**: Architecture Specification (supersedes legacy `{error, message, detail}` draft upon OpenAPI freeze).

---

## 1. Design Principles

1. **One Shared Response Envelope**: Every JSON REST endpoint returns `{ "success", "data", "meta", "error" }`. No endpoint invents a custom top-level wrapper.
2. **Domain Independence**: Domain core (`cha_bagan.domain` / `ops.domain`) remains pure Python with zero HTTP, FastAPI, or serialization dependencies. The response envelope lives strictly at the API boundary.
3. **Predictable Error Semantics**: Never return HTTP `200` for failed operations. Use exact HTTP status codes paired with a centralized machine-readable `error.code`.
4. **Zero Sensitive Leakage**: Never expose stack traces, SQL exceptions, local file paths, credentials, tokens, or submitted secret values in `error.message` or `error.details`.
5. **Protocol Fidelity**: SSE, binary downloads, Prometheus text metrics, and streaming responses preserve native wire protocols rather than wrapping streams in a single JSON envelope.
6. **UTC Internally, BST for Display**: All API timestamps use ISO 8601 / RFC 3339 UTC (`Z` suffix, e.g., `2026-12-04T14:30:00Z`). Frontend displays Bangladesh Standard Time (`UTC+6`, `Asia/Dhaka`).

---

## 2. Standard JSON Response Envelopes

### 2.1 Success Response (`ApiResponse<T>`)

```json
{
  "success": true,
  "data": {},
  "meta": {
    "request_id": "req_01HX8Y9Z0A1B2C3D4E5F6G7H8J",
    "timestamp": "2026-12-04T14:30:00Z",
    "api_version": "v1"
  },
  "error": null
}
```

- `success`: Always `true`.
- `data`: Endpoint payload (`object`, `array`, `boolean`, `number`, `string`, or `null`).
- `meta`: Always present (`ApiMeta`).
- `error`: Always `null`.

### 2.2 Error Response (`ApiErrorResponse`)

```json
{
  "success": false,
  "data": null,
  "meta": {
    "request_id": "req_01HX8Y9Z0A1B2C3D4E5F6G7H8J",
    "timestamp": "2026-12-04T14:30:00Z",
    "api_version": "v1"
  },
  "error": {
    "code": "RESOURCE_NOT_FOUND",
    "message": "The requested incident was not found.",
    "details": []
  }
}
```

- `success`: Always `false`.
- `data`: Always `null`.
- `meta`: Always present (`ApiMeta`).
- `error.code`: Stable `UPPER_SNAKE_CASE` code from Section 4.
- `error.message`: Safe, human-readable summary.
- `error.details`: Array of structured detail objects (empty `[]` when no field/context items apply).

---

## 3. Standardized Metadata & Pagination

### 3.1 Base Metadata (`ApiMeta`)

| Field | Type | Required | Description |
|---|---|---|---|
| `request_id` | `string` | Yes | Echoed from `X-Request-Id` header if valid, or server-generated (`req_<id>`). Propagated to logs, OTel spans, and error responses. |
| `timestamp` | `string` | Yes | Response generation time in RFC 3339 UTC (`YYYY-MM-DDTHH:MM:SSZ`). |
| `api_version` | `string` | Yes | Contract version (`"v1"`). |
| `pagination` | `PaginationMeta` | Conditional | Included only on paginated list responses. |

### 3.2 Pagination Convention (`PaginationMeta`)

- **Offset Pagination** (for bounded collections: `/api/v1/incidents`, `/api/v1/services`, `/api/v1/approvals`, `/api/v1/scenarios`):
  - Query parameters: `page` (default `1`, min `1`), `page_size` (default `20`, min `1`, max `100`).
  - `meta.pagination`:
    ```json
    {
      "page": 1,
      "page_size": 20,
      "total_items": 100,
      "total_pages": 5,
      "has_next": true,
      "has_previous": false
    }
    ```
- **Cursor Pagination** (for high-volume / append-only streams: `/api/v1/observations`, `/api/v1/revisions`, `/api/v1/history/{entity_id}`):
  - Avoids expensive `COUNT(*)` over large telemetry/event tables.
  - Query parameters: `cursor` (opaque string), `limit` (default `50`, max `200`).
  - `meta.pagination`:
    ```json
    {
      "page_size": 50,
      "has_next": true,
      "has_previous": false,
      "next_cursor": "cur_01HX9..."
    }
    ```
- `data` on paginated endpoints is always the array of items (`[...]`), never nested inside another `{ items: [...] }` wrapper (pagination lives strictly in `meta.pagination`).

---

## 4. Centralized Error-Code Catalog

### 4.1 Client Errors

| Code | HTTP | Meaning | When Returned | Retryable | User Resolvable |
|---|---|---|---|---|---|
| `VALIDATION_ERROR` | `422` | Field validation failed | Missing/invalid query, path, or JSON body fields | No (fix input) | Yes |
| `INVALID_REQUEST` | `400` | Malformed request | Unparseable JSON, invalid header/cursor syntax | No (fix input) | Yes |
| `UNAUTHORIZED` | `401` | Unauthenticated caller | Missing, expired, or invalid session/token | Re-auth | Yes |
| `FORBIDDEN` | `403` | Insufficient role/permission | Authenticated user lacks required operator/approver role | No | Escalate / switch role |
| `RESOURCE_NOT_FOUND` | `404` | Unknown entity ID | Unknown service, mesh object, revision, incident, run, or plan (never coerced!) | No | Yes (check ID) |
| `RESOURCE_CONFLICT` | `409` | Generic resource conflict | Concurrent modification or duplicate resource key | Maybe | Yes |
| `DUPLICATE_REQUEST` | `409` | In-flight duplicate | Concurrent request with same key still processing | Yes (backoff) | Wait / retry |
| `IDEMPOTENCY_CONFLICT` | `409` | Idempotency payload mismatch | Same `idempotency_key` reused with different action/payload digest | No (new key) | Yes |
| `RATE_LIMIT_EXCEEDED` | `429` | Too many requests | Caller or query-load budget exceeded | Yes (`Retry-After`) | Wait |
| `UNSUPPORTED_OPERATION` | `400` / `405` | Disallowed action/method | Unsupported media type or disabled operation | No | Yes |

### 4.2 Business & Workflow Errors

| Code | HTTP | Meaning | When Returned | Retryable | User Resolvable |
|---|---|---|---|---|---|
| `INVALID_STATE_TRANSITION` | `409` | Lifecycle guard violation | Command invalid from incident's current status (e.g., direct `DETECTED -> RESOLVED`) | No | Follow workflow |
| `APPROVAL_REQUIRED` | `409` | Missing human approval | Action requires named approval (`L1`/`L2` or non-idempotent/irreversible) | No | Grant approval |
| `APPROVAL_EXPIRED` | `409` | Approval TTL elapsed | Approval record expired before dispatch | No | Re-approve |
| `POLICY_VIOLATION` | `409` / `422` | Safety/policy rule blocked | Kill switch engaged (`L0`), disallowed target, or out-of-policy action | No | Check policy/kill switch |
| `SAFETY_CHECK_FAILED` | `409` | Safety chain guard blocked | Human change `<30m`, `EMERGENCY-` commit, GitOps self-heal ownership, sync window, or blast radius guard | No | Human review / Git PR |
| `REMEDIATION_REJECTED` | `409` | Remediation adapter refused | Compare-and-set field conflict or CI/sync precondition failed | No | Resolve conflict |
| `VERIFICATION_FAILED` | `409` | Recovery not verified | Closure attempted without `recovery_verified`, or R8 hold check still failing | No | Verify recovery first |
| `INCIDENT_ALREADY_CLOSED` | `409` | Incident is `RESOLVED` | Mutating command sent to closed incident (must `POST /reopen` first) | No | Reopen incident |
| `STALE_RESOURCE_VERSION` | `409` | Optimistic lock mismatch | Expected `version` does not match current incident/plan/SLO version | Refresh & retry | Yes |

### 4.3 Infrastructure & Server Errors

| Code | HTTP | Meaning | When Returned | Retryable | User Resolvable |
|---|---|---|---|---|---|
| `INTERNAL_SERVER_ERROR` | `500` | Unhandled server error | Unexpected backend fault (stack trace logged server-side, never returned) | Bounded | No |
| `SERVICE_UNAVAILABLE` | `503` | Critical store/service down | Primary DB unreachable or fail-closed safety gate active | Yes (backoff) | No |
| `DATABASE_ERROR` | `503` | Persistence failure | PostgreSQL query/transaction failure | Bounded | No |
| `EXTERNAL_SERVICE_ERROR` | `502` / `503` | Upstream adapter error | Local Git server or external integration returned error | Bounded | No |
| `AI_PROVIDER_ERROR` | `503` | Reasoning adapter outage | LLM timeout/circuit open; input preserved, incident routed to manual review | Fallback/manual | Use manual review |
| `TELEMETRY_UNAVAILABLE` | `503` | Telemetry backends down | Prometheus/Loki/Tempo or Collector unreachable; degraded read-only mode | Yes | Use cached/manual review |
| `DEPENDENCY_TIMEOUT` | `504` | Downstream timeout | Query/adapter exceeded bounded timeout | Bounded | Retry / narrow window |

### 4.4 Safe Error Examples

**Business Conflict (`SAFETY_CHECK_FAILED` — `409`)**:
```json
{
  "success": false,
  "data": null,
  "meta": {
    "request_id": "req_01HX8Y9Z111111111111111111",
    "timestamp": "2026-12-04T14:32:10Z",
    "api_version": "v1"
  },
  "error": {
    "code": "SAFETY_CHECK_FAILED",
    "message": "Automatic rollback refused by human_recency guard.",
    "details": [
      {
        "guard": "human_recency",
        "author": "farhana.akter@kolapata.example",
        "age_minutes": 22,
        "incident_status": "AWAITING_APPROVAL"
      }
    ]
  }
}
```

**Telemetry / AI Degraded (`AI_PROVIDER_ERROR` — `503`)**:
```json
{
  "success": false,
  "data": null,
  "meta": {
    "request_id": "req_01HX8Y9Z222222222222222222",
    "timestamp": "2026-12-04T14:33:00Z",
    "api_version": "v1"
  },
  "error": {
    "code": "AI_PROVIDER_ERROR",
    "message": "Reasoning provider unavailable; observations preserved for manual review.",
    "details": [
      {
        "fallback_mode": "manual_review",
        "observations_preserved": true
      }
    ]
  }
}
```

---

## 5. Validation Error Standard

Every `422` validation failure returns `error.code = "VALIDATION_ERROR"` with structured items in `error.details`:

```json
{
  "success": false,
  "data": null,
  "meta": {
    "request_id": "req_01HX8Y9Z333333333333333333",
    "timestamp": "2026-12-04T14:30:00Z",
    "api_version": "v1"
  },
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "One or more fields failed validation.",
    "details": [
      {
        "field": "page_size",
        "issue": "Must be between 1 and 100",
        "type": "out_of_range"
      }
    ]
  }
}
```

Rules:
- Each item in `details` MUST have `field` (dot-path string), `issue` (safe message), and `type` (stable machine string such as `missing`, `invalid_type`, `out_of_range`, `invalid_format`, `extra_forbidden`).
- **Never** echo raw submitted secret/token values or large payloads inside `details`.

---

## 6. Protocol-Specific Exceptions

### A. Server-Sent Events (`GET /api/v1/events`)
SSE uses `text/event-stream`, NOT a single JSON HTTP envelope. Each emitted event `data:` payload MUST follow:
```json
{
  "id": "evt_01HX8Y9Z444444444444444444",
  "type": "incident.updated",
  "timestamp": "2026-12-04T14:30:05Z",
  "request_id": "req_01HX8Y9Z000000000000000000",
  "version": "v1",
  "payload": {
    "incident_id": "INC-004",
    "status": "VERIFYING"
  }
}
```
- **Reconnect**: Clients send `Last-Event-ID`. Backend replays missed events from the shared DB outbox/event log. If the requested cursor has expired or a gap is detected, emit `event: resync_required` so the frontend refreshes snapshots via REST.
- **Duplicate handling**: Clients deduplicate by `id`.
- **Fallback**: Polling `GET /api/v1/incidents` / `GET /api/v1/platform/status` every 2–5s when SSE is disconnected.

### B. Binary File Downloads (e.g., PIR / Evidence Bundle Export)
- Success returns raw bytes with `Content-Type` (e.g., `application/pdf`, `text/markdown`, `application/zip`) and `Content-Disposition: attachment; filename="..."` plus `X-Request-Id`. Never wrap binary bytes in JSON.
- Errors BEFORE streaming begins return standard `ApiErrorResponse` JSON (`404`, `403`, `503`).

### C. Health & Metrics Endpoints (Outside `/api/v1` Prefix)
- **JSON Health Endpoints** (`GET /health/live`, `GET /health/ready`, `GET /api/v1/platform/status`): MUST use the standard `ApiResponse<T>` / `ApiErrorResponse` JSON envelope. (`/health/ready` returns `503` with `SERVICE_UNAVAILABLE` envelope when critical DB dependency is down so HAProxy ejects the instance.)
- **Prometheus Scrape Endpoint** (`GET /metrics`): Returns native Prometheus `text/plain; version=0.0.4` exposition format for Prometheus/OTel scraping.

### D. Streaming Responses
Long-lived chunked streams keep native framing; never buffer an entire stream to wrap it in `{success, data, meta, error}`. Pre-stream validation/auth errors still return `ApiErrorResponse`.

---

## 7. Backend Implementation Requirements

1. **Centralized Generic Pydantic Models** (`api/schemas.py`): `ApiMeta`, `PaginationMeta`, `ValidationDetail`, `ApiErrorBody`, `ApiResponse[T]`, `ApiErrorResponse`.
2. **Centralized Error Registry** (`api/errors.py`): `ErrorCode` `StrEnum` + HTTP status mapping + `AppApiError` base exception and domain-to-HTTP mappers.
3. **Domain Boundary**: Domain layer raises pure domain exceptions (`InvalidTransitionError`, `ClosureRefusedError`, etc.); API layer maps them to `ErrorCode` and `ApiErrorResponse`.
4. **Global FastAPI Exception Handlers**: Handle `AppApiError`, `RequestValidationError` (Pydantic -> `VALIDATION_ERROR`), `HTTPException`, and unhandled `Exception` (`INTERNAL_SERVER_ERROR` without stack trace leakage).
5. **Request ID Middleware**: Read/validate `X-Request-Id` or generate `req_<uuid/ulid>`; bind to contextvar for structured logs, OTel spans, response header `X-Request-Id`, and `meta.request_id`.
6. **UTC Timestamps**: Always serialize via shared UTC helper (`YYYY-MM-DDTHH:MM:SSZ`).
7. **OpenAPI Export**: Register standard envelope schemas in FastAPI so `/openapi.json` and `shared/openapi.json` reflect `ApiResponse<T>` and `ApiErrorResponse` on every route.
8. **Idempotency Order**: Validate in exact sequence: `field/type` (`422`) -> `identifier resolution` (`404`) -> `idempotency` (`200` replay with `ApiResponse` + `action_replayed` event, or `409 IDEMPOTENCY_CONFLICT` on digest mismatch) -> `authorization/approval` (`403`/`409`) -> `state preconditions` (`409`).

---

## 8. Frontend Integration Requirements (For Shared Contract Sync)

1. **Centralized Types** (`src/types/api.ts` / `api.generated.ts`): `ApiMeta`, `PaginationMeta`, `ValidationDetail`, `ApiResponse<T>`, `ApiErrorResponse`, `ApiResult<T>`.
2. **Single `apiFetch<T>` Client** (`src/lib/api.ts`):
   - Attaches/generates `X-Request-Id` per request.
   - Unwraps `envelope.data` (and `envelope.meta.pagination` for list hooks) when `response.ok && body.success === true`.
   - Normalizes all failures (`!response.ok || body.success === false`) into `ApiError(status, body.error.code, body.error.message, body.error.details, body.meta.request_id)`.
   - Handles `401` (redirect/re-auth), `403` (permission banner), `404` (unknown ID state), `409` (specific conflict banner naming guard/version/approval), `422` (field-level form errors from `details`), `429` (bounded backoff), `5xx`/`503` (preserve last known TanStack Query data, mark stale, offer retry/manual review).
   - No component/page may parse raw `fetch` JSON or custom error bodies directly.

---

## 9. Complete Endpoint Inventory (`/api/v1` + Health/Metrics)

| Method & Path | Response Type | Notes |
|---|---|---|
| `GET /health/live`, `GET /health/ready` | `ApiResponse<HealthDto>` | Outside `/api/v1` prefix; `503` envelope if unready |
| `GET /metrics` | Prometheus text | Native exposition exception |
| `GET /api/v1/services` | `ApiResponse<ServiceDto[]>` | Paginated (`offset`) |
| `GET /api/v1/slo` | `ApiResponse<SloServiceDto[]>` | Includes configurable objective, exclusions, windows |
| `PATCH /api/v1/slo/{id}` | `ApiResponse<SloServiceDto>` | Triggers recompute on stored data |
| `GET /api/v1/observations` | `ApiResponse<ObservationDto[]>` | Paginated (`cursor`) |
| `GET /api/v1/revisions` | `ApiResponse<RevisionDto[]>` | Paginated (`cursor`) |
| `GET /api/v1/incidents` | `ApiResponse<IncidentSummaryDto[]>` | Paginated (`offset`) |
| `GET /api/v1/incidents/{id}` | `ApiResponse<IncidentDetailDto>` | Full detail + advisory `permitted_commands` |
| `PATCH /api/v1/incidents/{id}` | `ApiResponse<IncidentDetailDto>` | Severity/review update with `version` |
| `POST /api/v1/incidents/{id}/attribution` | `ApiResponse<IncidentDetailDto>` | Confirm/correct/decline |
| `POST /api/v1/incidents/{id}/plans` | `ApiResponse<PlanDto>` | Propose ladder plan |
| `POST /api/v1/incidents/{id}/approvals` | `ApiResponse<ApprovalDto>` | Approve/reject/escalate |
| `POST /api/v1/incidents/{id}/actions` | `ApiResponse<ActionExecutionDto>` | Idempotent; `200` replay on duplicate key+digest |
| `POST /api/v1/incidents/{id}/verification` | `ApiResponse<VerificationDto>` | Evaluator run (never trusts raw bool) |
| `POST /api/v1/incidents/{id}/closure` | `ApiResponse<IncidentDetailDto>` | Requires `recovery_verified` |
| `POST /api/v1/incidents/{id}/reopen`, `/resume` | `ApiResponse<IncidentDetailDto>` | Preserves prior closure/escalation |
| `GET /api/v1/history/{entity_id}` | `ApiResponse<HistoryEventDto[]>` | Paginated (`cursor`) |
| `GET /api/v1/topology`, `/approvals`, `/alerts`, `/scenarios`, `/platform/status` | `ApiResponse<...>` | Standard envelope |
| `GET /api/v1/agent/runs`, `/agent/runs/{id}`, `POST .../takeover` | `ApiResponse<...>` | Trajectory & human takeover |
| `POST /api/v1/scenarios/{id}/runs`, `POST /api/v1/runs/{id}/faults` | `ApiResponse<RunDto>` (`202` queued) | Scenario & fault injection |
| `POST /api/v1/controls/autonomy`, `/controls/kill-switch` | `ApiResponse<ControlStateDto>` | Server-verified role |
| `GET /api/v1/events` | SSE `text/event-stream` | Standardized SSE event JSON payload |

---

## 10. Backward Compatibility & Migration Strategy

Current repository state observed during audit:
- `backend/src/cha_bagan/adapters/api.py` (early P1 prototype) currently serves routes without `/api/v1`, returns bare payloads on success, and returns `{error, message, detail}` on errors.
- `frontend/src/lib/api.ts` and `frontend/src/types/api.ts` currently expect `/api/v1`, `{error, message, detail}` errors, and `{items, total, next_cursor, source}` pagination.

**Migration steps (execute together during `07-api-integration` / `02-api-state` OpenAPI freeze)**:
1. Record the envelope switch in `shared/HANDOFF.md` and update `shared/API_CONTRACT.md`.
2. Update `backend` routes to mount under `/api/v1` (keeping `/health/live`, `/health/ready`, `/metrics` at root) and wrap all JSON responses in `ApiResponse[T]` / `ApiErrorResponse`.
3. Export `shared/openapi.json` from FastAPI.
4. Update `frontend/src/types/api.ts` (or regenerate `api.generated.ts`) and `frontend/src/lib/api.ts` + `mock-adapter.ts` to unwrap `{success, data, meta, error}`.
5. Run full contract test suite on both backend and frontend before removing any legacy route aliases.

---

## 11. API Response Compliance Checklist

Every JSON REST endpoint MUST pass:
- [ ] **Success Contract**: `2xx` returns `{success: true, data, meta: {request_id, timestamp, api_version}, error: null}`.
- [ ] **Error Contract**: `4xx`/`5xx` returns `{success: false, data: null, meta: {...}, error: {code, message, details}}`.
- [ ] **Validation Contract**: `422` returns `VALIDATION_ERROR` with `details: [{field, issue, type}]` and no secret echoes.
- [ ] **Pagination Contract**: List endpoints return `data: [...]` and `meta.pagination` matching offset or cursor schema.
- [ ] **Request ID Propagation**: `X-Request-Id` matches `meta.request_id` and structured log/trace attributes.
- [ ] **UTC Timestamp Format**: `meta.timestamp` and DTO timestamps match `YYYY-MM-DDTHH:MM:SSZ`.
- [ ] **Auth Errors**: `401 UNAUTHORIZED` and `403 FORBIDDEN` match standard envelope.
- [ ] **Idempotency**: Duplicate key+digest returns `200` original result in `ApiResponse`; key+different digest returns `409 IDEMPOTENCY_CONFLICT`.
- [ ] **OpenAPI Validation**: Generated `/openapi.json` schema matches live responses.
- [ ] **SSE Contract**: `/api/v1/events` emits `{id, type, timestamp, request_id, version, payload}` and supports `Last-Event-ID`.
