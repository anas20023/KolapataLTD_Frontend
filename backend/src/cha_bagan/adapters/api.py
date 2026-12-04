from __future__ import annotations

import json
import os
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from math import ceil
from pathlib import Path
from typing import Any

import yaml
from fastapi import APIRouter, FastAPI, Header, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, PlainTextResponse, StreamingResponse
from pydantic import BaseModel, Field

from cha_bagan.adapters.api_schemas import (
    ApiErrorBody,
    ApiErrorResponse,
    ApiMeta,
    ApiResponse,
    AppApiError,
    ErrorCode,
    PaginationMeta,
    utc_now_iso,
)
from cha_bagan.adapters.db import SqlAlchemyAuditStore, load_database_url
from cha_bagan.adapters.reasoning import FaultReplayReasoningAdapter
from cha_bagan.adapters.seed import seed_from_fixtures
from cha_bagan.adapters.startup_checks import check_external_services
from cha_bagan.adapters.telemetry_meta import trace_stage
from cha_bagan.domain.agent_loop import run_bounded_agent
from cha_bagan.domain.guardrails import AgentBudget
from cha_bagan.domain.lifecycle import (
    ClosureRefusedError,
    InvalidTransitionError,
    close_incident,
    execute_idempotent_action,
    transition_incident,
)
from cha_bagan.domain.models import (
    AutonomyLevel,
    HistoryEvent,
    IdempotencyClass,
    IncidentStatus,
    RemediationPlan,
    Severity,
)
from cha_bagan.domain.observability import evaluate_three_alerts
from cha_bagan.domain.safety import LadderLevel, SafetyContext, evaluate_safety_chain

CONFIG_PATH = Path(__file__).resolve().parents[3] / "config" / "slo.yaml"

def format_sse_event(event: dict[str, Any]) -> str:
    return f"id: {event['id']}\nevent: {event['type']}\ndata: {json.dumps(event)}\n\n"


TAGS_METADATA = [
    {"name": "Health", "description": "Liveness, readiness, and Prometheus metrics endpoints."},
    {"name": "Configuration", "description": "Service directory and externalized SLO configuration."},
    {"name": "Telemetry", "description": "Stored observations and configuration revisions."},
    {"name": "Platform", "description": "Self-observability, alerts, and SSE event stream."},
    {"name": "Incidents", "description": "IncidentCommand driving port: inspect, attribute, plan, approve, execute, verify, close."},
    {"name": "History", "description": "Immutable decision and audit event log."},
]


def _request_id(request: Request | None) -> str:
    if request is not None and hasattr(request.state, "request_id"):
        return str(request.state.request_id)
    return f"req_{uuid.uuid4().hex[:16]}"


def _ok(request: Request | None, data: Any, pagination: PaginationMeta | None = None) -> dict[str, Any]:
    return ApiResponse(
        success=True,
        data=data,
        meta=ApiMeta(
            request_id=_request_id(request),
            timestamp=utc_now_iso(),
            api_version="v1",
            pagination=pagination,
        ),
        error=None,
    ).model_dump()


def _error_json(
    request: Request | None,
    status_code: int,
    code: ErrorCode,
    message: str,
    details: list[dict[str, Any]] | None = None,
) -> JSONResponse:
    rid = _request_id(request)
    body = ApiErrorResponse(
        success=False,
        data=None,
        meta=ApiMeta(request_id=rid, timestamp=utc_now_iso(), api_version="v1"),
        error=ApiErrorBody(code=code, message=message, details=details or []),
    ).model_dump()
    return JSONResponse(status_code=status_code, content=body, headers={"X-Request-Id": rid})


class HealthDto(BaseModel):
    status: str


class IncidentSummaryDto(BaseModel):
    id: str
    summary: str
    severity: str
    status: str
    error_budget_consumed: float


class IncidentDetailDto(IncidentSummaryDto):
    severity_reason: str
    attributed_cause: dict[str, Any] | None = None
    blast_radius: list[str]
    error_budget_remaining: float


class IncidentPatchRequest(BaseModel):
    severity: Severity | None = None
    severity_reason: str | None = None
    request_review: bool = False
    actor: str = Field(..., examples=["sre-demo"])


class AttributionRequest(BaseModel):
    decision: str = Field(..., pattern="^(confirm|correct|decline)$", examples=["confirm"])
    object_kind: str | None = Field(default=None, examples=["DestinationRule"])
    object_name: str | None = Field(default=None, examples=["ledger-service"])
    field: str | None = Field(default=None, examples=["trafficPolicy.connectionPool.tcp.maxConnections"])
    previous_value: str | None = Field(default=None, examples=["200"])
    current_value: str | None = Field(default=None, examples=["20"])
    change_event: str | None = Field(default=None, examples=["a41f9c2"])
    ruled_out: list[str] = Field(default_factory=list)
    actor: str = Field(..., examples=["sre-demo"])
    rationale: str = Field(default="", examples=["Verified against UO metric and span."])


class PlanRequest(BaseModel):
    ladder_level: LadderLevel = Field(default=LadderLevel.ROLL_BACK)
    action: str = Field(default="roll_back", examples=["roll_back"])
    target: str = Field(..., examples=["DestinationRule/ledger-service"])
    idempotency_class: IdempotencyClass = Field(default=IdempotencyClass.IDEMPOTENT)
    reversibility: str = Field(default="reversible")
    self_heal_active: bool = Field(default=False)
    autonomy_level: AutonomyLevel = Field(default=AutonomyLevel.L1)
    actor: str = Field(..., examples=["platform-planner"])


class ApprovalRequest(BaseModel):
    plan_id: str = Field(..., examples=["PLAN-001"])
    decision: str = Field(..., pattern="^(approve|reject|escalate)$", examples=["approve"])
    actor: str = Field(..., examples=["sre-demo"])
    rationale: str = Field(default="", examples=["Approved after checking diff."])


class VerificationRequest(BaseModel):
    recovered: bool = Field(..., examples=[True])
    actor: str = Field(..., examples=["slo-verifier"])
    note: str = Field(default="", examples=["Edge SLI returned to 99.95%."])


class HistoryEventDto(BaseModel):
    id: str
    entity_id: str
    event_type: str
    actor: str
    timestamp: str
    note: str


class ActionRequest(BaseModel):
    action: str = Field(..., examples=["roll_back"])
    target: str = Field(..., examples=["DestinationRule/ledger-service"])
    actor: str = Field(..., examples=["sre-demo"])
    idempotency_key: str = Field(..., examples=["revert-ledger-maxconn-001"])
    approved: bool = Field(default=False, examples=[True])
    self_heal_active: bool = Field(default=False)


class ActionExecutionDto(BaseModel):
    replayed: bool
    result: dict[str, Any]


class ClosureRequest(BaseModel):
    actor: str = Field(..., examples=["sre-demo"])
    budget_consumed: float = Field(default=0.0, ge=0.0, examples=[0.0164])


class ClosureDto(BaseModel):
    status: str
    error_budget_consumed: float


class KillSwitchRequest(BaseModel):
    engaged: bool
    actor: str = Field(..., examples=["sre-demo"])


class AutonomyRequest(BaseModel):
    level: AutonomyLevel
    actor: str = Field(..., examples=["sre-demo"])


class AgentRunRequest(BaseModel):
    incident_id: str = Field(..., examples=["INC-001"])
    adapter: str = Field(default="rules", pattern="^(rules|fault|llm)$")
    known_evidence_ids: list[str] = Field(default_factory=lambda: ["MET-A4", "LOG-A1", "SPN-A3", "CFG-014"])
    untrusted_texts: list[str] = Field(default_factory=list)


def app_api_error_handler(request: Request, exc: AppApiError) -> JSONResponse:
    return _error_json(request, exc.status_code, exc.code, exc.message, exc.details)


def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    details = [
        {
            "field": ".".join(str(part) for part in err.get("loc", []) if part != "body"),
            "issue": str(err.get("msg", "Invalid value")),
            "type": str(err.get("type", "validation_error")),
        }
        for err in exc.errors()
    ]
    return _error_json(
        request, 422, ErrorCode.VALIDATION_ERROR, "One or more fields failed validation.", details
    )


def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    code = ErrorCode.RESOURCE_NOT_FOUND if exc.status_code == 404 else ErrorCode.INVALID_REQUEST
    return _error_json(request, exc.status_code, code, str(exc.detail))


def unhandled_exception_handler(request: Request, _exc: Exception) -> JSONResponse:
    return _error_json(
        request, 500, ErrorCode.INTERNAL_SERVER_ERROR, "An unexpected internal server error occurred."
    )


def create_app(database_url: str | None = None, seed: bool = True) -> FastAPI:
    db_url = database_url or load_database_url()
    is_explicit = database_url is not None
    store = SqlAlchemyAuditStore(db_url, create_schema=is_explicit)
    if is_explicit and seed:
        seed_from_fixtures(store)

    @asynccontextmanager
    async def lifespan(fastapi_app: FastAPI):  # type: ignore[no-untyped-def]
        checks = check_external_services(store)
        fastapi_app.state.startup_checks = checks
        db_check = next((c for c in checks if c.service == "PostgreSQL"), None)
        if db_check and not db_check.connected:
            raise RuntimeError(f"PostgreSQL connection failed on startup: {db_check.reason}")
        store.ensure_schema()
        if seed:
            seed_from_fixtures(store)
        yield

    app = FastAPI(
        title="CHA-BAGAN OPS AI",
        description="Standardized /api/v1 IncidentCommand REST API with {success, data, meta, error} response envelope.",
        version="1.0.0",
        openapi_tags=TAGS_METADATA,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )
    app.state.store = store
    app.state.autonomy = AutonomyLevel(os.getenv("DEFAULT_AUTONOMY_LEVEL", "L1"))
    app.state.kill_switch_engaged = False

    app.add_exception_handler(AppApiError, app_api_error_handler)
    app.add_exception_handler(RequestValidationError, validation_error_handler)
    app.add_exception_handler(HTTPException, http_exception_handler)
    app.add_exception_handler(Exception, unhandled_exception_handler)

    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next: Any) -> Any:
        rid = request.headers.get("X-Request-Id") or f"req_{uuid.uuid4().hex[:16]}"
        request.state.request_id = rid
        response = await call_next(request)
        response.headers["X-Request-Id"] = rid
        return response

    @app.get("/health/live", tags=["Health"], response_model=ApiResponse[HealthDto], summary="Liveness probe")
    def health_live(request: Request = None) -> dict[str, Any]:  # type: ignore[assignment]
        return _ok(request, {"status": "ok"})

    @app.get(
        "/health/ready",
        tags=["Health"],
        response_model=ApiResponse[HealthDto],
        responses={503: {"model": ApiErrorResponse}},
        summary="Readiness probe",
    )
    def health_ready(request: Request = None) -> dict[str, Any]:  # type: ignore[assignment]
        try:
            store.ping()
        except Exception as exc:
            raise AppApiError(
                ErrorCode.SERVICE_UNAVAILABLE,
                "Database readiness check failed.",
                details=[{"dependency": "postgres"}],
            ) from exc
        return _ok(request, {"status": "ready"})

    @app.get("/metrics", tags=["Health"], summary="Prometheus metrics exposition")
    def metrics() -> PlainTextResponse:
        count = len(store.list_incidents())
        return PlainTextResponse(f"# TYPE cha_bagan_incidents_total gauge\ncha_bagan_incidents_total {count}\n")

    v1 = APIRouter(prefix="/api/v1")

    @v1.get("/services", tags=["Configuration"], response_model=ApiResponse[dict[str, Any]], summary="List services")
    def list_services(request: Request = None) -> dict[str, Any]:  # type: ignore[assignment]
        cfg = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8")).get("slo", {})
        return _ok(
            request,
            {
                "edge_service": cfg.get("edge_service"),
                "edge_path_services": cfg.get("edge_path_services", []),
                "off_path_services": cfg.get("off_path_services", []),
            },
        )

    @v1.get("/slo", tags=["Configuration"], response_model=ApiResponse[dict[str, Any]], summary="Get SLO config")
    def get_slo(request: Request = None) -> dict[str, Any]:  # type: ignore[assignment]
        return _ok(request, yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8")))

    @v1.get("/observations", tags=["Telemetry"], response_model=ApiResponse[list[dict[str, Any]]], summary="List observations")
    def list_observations(
        service: str | None = None,
        limit: int = Query(default=50, ge=1, le=200),
        request: Request = None,  # type: ignore[assignment]
    ) -> dict[str, Any]:
        items = store.list_observations(service=service, limit=limit + 1)
        has_next = len(items) > limit
        sliced = items[:limit]
        pagination = PaginationMeta(
            page_size=limit,
            has_next=has_next,
            has_previous=False,
            next_cursor=sliced[-1]["id"] if has_next and sliced else None,
        )
        return _ok(request, sliced, pagination=pagination)

    @v1.get("/revisions", tags=["Telemetry"], response_model=ApiResponse[list[dict[str, Any]]], summary="List config revisions")
    def list_revisions(
        object_name: str | None = None,
        limit: int = Query(default=50, ge=1, le=200),
        request: Request = None,  # type: ignore[assignment]
    ) -> dict[str, Any]:
        revs = store.list_revisions(object_name=object_name, limit=limit + 1)
        has_next = len(revs) > limit
        sliced = revs[:limit]
        data = [
            {
                "id": r.id,
                "repository": r.repository,
                "path": r.path,
                "object_kind": r.object_kind,
                "object_name": r.object_name,
                "field": r.field_name,
                "previous_value": r.previous_value,
                "current_value": r.current_value,
                "commit_sha": r.commit_sha,
                "author": r.author,
                "committed_at": r.committed_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "message": r.message,
                "is_emergency": r.is_emergency,
            }
            for r in sliced
        ]
        pagination = PaginationMeta(
            page_size=limit,
            has_next=has_next,
            has_previous=False,
            next_cursor=sliced[-1].id if has_next and sliced else None,
        )
        return _ok(request, data, pagination=pagination)

    @v1.get("/incidents", tags=["Incidents"], response_model=ApiResponse[list[IncidentSummaryDto]], summary="List incidents")
    def list_incidents(
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=20, ge=1, le=100),
        request: Request = None,  # type: ignore[assignment]
    ) -> dict[str, Any]:
        all_items = store.list_incidents()
        total = len(all_items)
        total_pages = max(1, ceil(total / page_size)) if total else 0
        start = (page - 1) * page_size
        slice_items = all_items[start : start + page_size]
        payload = [
            {
                "id": i.id,
                "summary": i.summary,
                "severity": i.severity.value,
                "status": i.status.value,
                "error_budget_consumed": i.error_budget_consumed,
            }
            for i in slice_items
        ]
        pagination = PaginationMeta(
            page=page,
            page_size=page_size,
            total_items=total,
            total_pages=total_pages,
            has_next=page < total_pages,
            has_previous=page > 1,
        )
        return _ok(request, payload, pagination=pagination)

    @v1.get(
        "/incidents/{incident_id}",
        tags=["Incidents"],
        response_model=ApiResponse[IncidentDetailDto],
        responses={404: {"model": ApiErrorResponse}},
        summary="Get incident details",
    )
    def get_incident(incident_id: str, request: Request = None) -> dict[str, Any]:  # type: ignore[assignment]
        inc = store.get_incident(incident_id)
        if inc is None:
            raise AppApiError(ErrorCode.RESOURCE_NOT_FOUND, f"Unknown incident: {incident_id}", [{"entity": "incident", "id": incident_id}])
        return _ok(
            request,
            {
                "id": inc.id,
                "summary": inc.summary,
                "severity": inc.severity.value,
                "severity_reason": inc.severity_reason,
                "status": inc.status.value,
                "attributed_cause": inc.attributed_cause,
                "blast_radius": inc.blast_radius,
                "error_budget_consumed": inc.error_budget_consumed,
                "error_budget_remaining": inc.error_budget_remaining,
            },
        )

    @v1.patch(
        "/incidents/{incident_id}",
        tags=["Incidents"],
        response_model=ApiResponse[IncidentDetailDto],
        responses={404: {"model": ApiErrorResponse}, 409: {"model": ApiErrorResponse}},
        summary="Update severity or request manual review",
    )
    def patch_incident(
        incident_id: str,
        body: IncidentPatchRequest,
        request: Request = None,  # type: ignore[assignment]
    ) -> dict[str, Any]:
        inc = store.get_incident(incident_id)
        if inc is None:
            raise AppApiError(ErrorCode.RESOURCE_NOT_FOUND, f"Unknown incident: {incident_id}", [{"entity": "incident", "id": incident_id}])
        now = datetime.now(UTC)
        if body.severity is not None:
            inc.severity = body.severity
            if body.severity_reason:
                inc.severity_reason = body.severity_reason
            store.append_history(HistoryEvent(f"EVT-{uuid.uuid4().hex[:8]}", inc.id, "severity_changed", body.actor, now, f"Severity set to {body.severity.value}: {inc.severity_reason}"))
        if body.request_review and inc.status != IncidentStatus.NEEDS_REVIEW:
            try:
                transition_incident(inc, IncidentStatus.NEEDS_REVIEW)
            except InvalidTransitionError as exc:
                raise AppApiError(ErrorCode.INVALID_STATE_TRANSITION, str(exc), [{"current_status": inc.status.value}]) from exc
            store.append_history(HistoryEvent(f"EVT-{uuid.uuid4().hex[:8]}", inc.id, "cause_declined", body.actor, now, "Moved to NEEDS_REVIEW by operator."))
        store.save_incident(inc)
        return get_incident(incident_id, request)

    @v1.post(
        "/incidents/{incident_id}/attribution",
        tags=["Incidents"],
        response_model=ApiResponse[IncidentDetailDto],
        responses={404: {"model": ApiErrorResponse}, 409: {"model": ApiErrorResponse}},
        summary="Confirm, correct, or decline incident attribution",
    )
    def post_attribution(
        incident_id: str,
        body: AttributionRequest,
        request: Request = None,  # type: ignore[assignment]
    ) -> dict[str, Any]:
        inc = store.get_incident(incident_id)
        if inc is None:
            raise AppApiError(ErrorCode.RESOURCE_NOT_FOUND, f"Unknown incident: {incident_id}", [{"entity": "incident", "id": incident_id}])
        now = datetime.now(UTC)
        if body.decision == "decline":
            if inc.status == IncidentStatus.DETECTED:
                transition_incident(inc, IncidentStatus.ATTRIBUTING)
            if inc.status != IncidentStatus.NEEDS_REVIEW:
                try:
                    transition_incident(inc, IncidentStatus.NEEDS_REVIEW)
                except InvalidTransitionError as exc:
                    raise AppApiError(ErrorCode.INVALID_STATE_TRANSITION, str(exc), [{"current_status": inc.status.value}]) from exc
            store.append_history(HistoryEvent(f"EVT-{uuid.uuid4().hex[:8]}", inc.id, "cause_declined", body.actor, now, body.rationale or "Attribution declined."))
        else:
            if not (body.object_kind and body.object_name and body.field and body.change_event):
                raise AppApiError(ErrorCode.VALIDATION_ERROR, "Confirmed attribution requires object_kind, object_name, field, and change_event.")
            inc.attributed_cause = {
                "object_kind": body.object_kind,
                "object_name": body.object_name,
                "field": body.field,
                "previous_value": body.previous_value,
                "current_value": body.current_value,
                "change_event": body.change_event,
                "ruled_out": body.ruled_out,
            }
            if inc.status in {IncidentStatus.DETECTED, IncidentStatus.NEEDS_REVIEW}:
                transition_incident(inc, IncidentStatus.ATTRIBUTING)
            if inc.status == IncidentStatus.ATTRIBUTING:
                transition_incident(inc, IncidentStatus.ATTRIBUTED)
            store.append_history(HistoryEvent(f"EVT-{uuid.uuid4().hex[:8]}", inc.id, "cause_attributed", body.actor, now, f"{body.object_kind}/{body.object_name}.{body.field} ({body.change_event})"))
        store.save_incident(inc)
        return get_incident(incident_id, request)

    @v1.post(
        "/incidents/{incident_id}/plans",
        tags=["Incidents"],
        response_model=ApiResponse[dict[str, Any]],
        responses={404: {"model": ApiErrorResponse}, 409: {"model": ApiErrorResponse}},
        summary="Propose remediation ladder plan and evaluate safety chain",
    )
    def create_plan(
        incident_id: str,
        body: PlanRequest,
        request: Request = None,  # type: ignore[assignment]
    ) -> dict[str, Any]:
        inc = store.get_incident(incident_id)
        if inc is None:
            raise AppApiError(ErrorCode.RESOURCE_NOT_FOUND, f"Unknown incident: {incident_id}", [{"entity": "incident", "id": incident_id}])
        if inc.status == IncidentStatus.ATTRIBUTED:
            transition_incident(inc, IncidentStatus.PLANNING)
        elif inc.status != IncidentStatus.PLANNING:
            raise AppApiError(ErrorCode.INVALID_STATE_TRANSITION, f"Cannot create plan from {inc.status.value}.", [{"current_status": inc.status.value}])

        now = datetime.now(UTC)
        revs = store.list_revisions(limit=1)
        safety = evaluate_safety_chain(
            SafetyContext(
                now_utc=now,
                revision=revs[0] if revs else None,
                self_heal_active=body.self_heal_active,
                in_sync_window=False,
                idempotency_class=body.idempotency_class,
                reversible=(body.reversibility == "reversible"),
                blast_radius_services=inc.blast_radius,
                autonomy_level=body.autonomy_level,
                human_approved=False,
            )
        )
        plan = RemediationPlan(
            id=f"PLAN-{uuid.uuid4().hex[:6]}",
            incident_id=inc.id,
            actions=[{"action": body.action, "target": body.target, "ladder_level": body.ladder_level.value}],
            ladder_level=body.ladder_level.value,
            idempotency_class=body.idempotency_class,
            reversibility=body.reversibility,
            blast_radius=inc.blast_radius,
            requires_approval=(not safety.allowed),
            approval_state="ESCALATED" if safety.escalate else ("PENDING" if not safety.allowed else "AUTO_APPROVED"),
        )
        store.save_plan(plan)
        if safety.escalate:
            transition_incident(inc, IncidentStatus.ESCALATED)
            store.append_history(HistoryEvent(f"EVT-{uuid.uuid4().hex[:8]}", inc.id, "incident_escalated", body.actor, now, safety.reason))
        elif safety.requires_approval:
            transition_incident(inc, IncidentStatus.AWAITING_APPROVAL)
            store.append_history(HistoryEvent(f"EVT-{uuid.uuid4().hex[:8]}", inc.id, "approval_requested", body.actor, now, safety.reason))
        else:
            transition_incident(inc, IncidentStatus.EXECUTING)
            store.append_history(HistoryEvent(f"EVT-{uuid.uuid4().hex[:8]}", inc.id, "plan_proposed", body.actor, now, f"Auto-approved {body.ladder_level.value}."))
        store.save_incident(inc)
        return _ok(
            request,
            {
                "plan_id": plan.id,
                "ladder_level": plan.ladder_level,
                "requires_approval": plan.requires_approval,
                "approval_state": plan.approval_state,
                "blocking_guard": safety.blocking_guard,
                "reason": safety.reason,
                "incident_status": inc.status.value,
            },
        )

    @v1.post(
        "/incidents/{incident_id}/approvals",
        tags=["Incidents"],
        response_model=ApiResponse[dict[str, Any]],
        responses={404: {"model": ApiErrorResponse}, 409: {"model": ApiErrorResponse}},
        summary="Approve, reject, or escalate a remediation plan",
    )
    def post_approval(
        incident_id: str,
        body: ApprovalRequest,
        request: Request = None,  # type: ignore[assignment]
    ) -> dict[str, Any]:
        inc = store.get_incident(incident_id)
        if inc is None:
            raise AppApiError(ErrorCode.RESOURCE_NOT_FOUND, f"Unknown incident: {incident_id}", [{"entity": "incident", "id": incident_id}])
        plan = store.get_latest_plan(incident_id)
        if plan is None or plan.id != body.plan_id:
            raise AppApiError(ErrorCode.RESOURCE_NOT_FOUND, f"Unknown plan: {body.plan_id}", [{"entity": "plan", "id": body.plan_id}])
        now = datetime.now(UTC)
        if body.decision == "approve":
            if inc.status == IncidentStatus.AWAITING_APPROVAL:
                transition_incident(inc, IncidentStatus.EXECUTING)
            plan.approval_state = "APPROVED"
            store.save_plan(plan, approved_by=body.actor, rationale=body.rationale)
        elif body.decision == "reject":
            if inc.status == IncidentStatus.AWAITING_APPROVAL:
                transition_incident(inc, IncidentStatus.NEEDS_REVIEW)
            plan.approval_state = "REJECTED"
            store.save_plan(plan, approved_by=body.actor, rationale=body.rationale)
            store.append_history(HistoryEvent(f"EVT-{uuid.uuid4().hex[:8]}", inc.id, "action_refused", body.actor, now, body.rationale or "Plan rejected."))
        else:
            if inc.status in {IncidentStatus.PLANNING, IncidentStatus.EXECUTING, IncidentStatus.VERIFYING}:
                transition_incident(inc, IncidentStatus.ESCALATED)
            plan.approval_state = "ESCALATED"
            store.save_plan(plan, approved_by=body.actor, rationale=body.rationale)
            store.append_history(HistoryEvent(f"EVT-{uuid.uuid4().hex[:8]}", inc.id, "incident_escalated", body.actor, now, body.rationale or "Escalated."))
        store.save_incident(inc)
        return _ok(request, {"plan_id": plan.id, "approval_state": plan.approval_state, "incident_status": inc.status.value})

    @v1.post(
        "/incidents/{incident_id}/verification",
        tags=["Incidents"],
        response_model=ApiResponse[dict[str, Any]],
        responses={404: {"model": ApiErrorResponse}, 409: {"model": ApiErrorResponse}},
        summary="Record verification result (recovered or return to planning)",
    )
    def post_verification(
        incident_id: str,
        body: VerificationRequest,
        request: Request = None,  # type: ignore[assignment]
    ) -> dict[str, Any]:
        inc = store.get_incident(incident_id)
        if inc is None:
            raise AppApiError(ErrorCode.RESOURCE_NOT_FOUND, f"Unknown incident: {incident_id}", [{"entity": "incident", "id": incident_id}])
        if inc.status != IncidentStatus.VERIFYING:
            raise AppApiError(ErrorCode.INVALID_STATE_TRANSITION, f"Cannot verify from status {inc.status.value}.", [{"current_status": inc.status.value}])
        now = datetime.now(UTC)
        if body.recovered:
            store.append_history(HistoryEvent(f"EVT-{uuid.uuid4().hex[:8]}", inc.id, "recovery_verified", body.actor, now, body.note or "Indicator recovered."))
        else:
            transition_incident(inc, IncidentStatus.PLANNING)
            store.save_incident(inc)
            store.append_history(HistoryEvent(f"EVT-{uuid.uuid4().hex[:8]}", inc.id, "action_refused", body.actor, now, body.note or "Verification failed; returning to PLANNING."))
        return _ok(request, {"recovered": body.recovered, "incident_status": inc.status.value})

    @v1.get("/history/{entity_id}", tags=["History"], response_model=ApiResponse[list[HistoryEventDto]], summary="Get entity history")
    def get_history(
        entity_id: str,
        limit: int = Query(default=50, ge=1, le=200),
        request: Request = None,  # type: ignore[assignment]
    ) -> dict[str, Any]:
        events = store.get_history(entity_id)
        sliced = events[:limit]
        payload = [
            {
                "id": e.id,
                "entity_id": e.entity_id,
                "event_type": e.event_type,
                "actor": e.actor,
                "timestamp": e.timestamp.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "note": e.note,
            }
            for e in sliced
        ]
        pagination = PaginationMeta(
            page_size=limit,
            has_next=len(events) > limit,
            has_previous=False,
            next_cursor=events[limit].id if len(events) > limit else None,
        )
        return _ok(request, payload, pagination=pagination)

    @v1.post(
        "/incidents/{incident_id}/actions",
        tags=["Incidents"],
        response_model=ApiResponse[ActionExecutionDto],
        responses={404: {"model": ApiErrorResponse}, 409: {"model": ApiErrorResponse}},
        summary="Execute an approved remediation action (idempotent)",
    )
    def execute_action(
        incident_id: str,
        body: ActionRequest,
        request: Request = None,  # type: ignore[assignment]
    ) -> dict[str, Any]:
        inc = store.get_incident(incident_id)
        if inc is None:
            raise AppApiError(ErrorCode.RESOURCE_NOT_FOUND, f"Unknown incident: {incident_id}", [{"entity": "incident", "id": incident_id}])

        existing = store.get_idempotency_result(body.idempotency_key)
        applied: dict[str, dict[str, Any]] = {}
        if existing is not None:
            applied[body.idempotency_key] = existing
            outcome = execute_idempotent_action(
                incident_id=incident_id,
                idempotency_key=body.idempotency_key,
                actor=body.actor,
                now_utc=datetime.now(UTC),
                applied_keys=applied,
                executor=dict,
                event_id=f"EVT-{uuid.uuid4().hex[:8]}",
            )
            store.append_history(outcome.history_event)
            return _ok(request, {"replayed": True, "result": outcome.result})

        now = datetime.now(UTC)
        revs = store.list_revisions(limit=1)
        safety = evaluate_safety_chain(
            SafetyContext(
                now_utc=now,
                revision=revs[0] if revs else None,
                self_heal_active=body.self_heal_active,
                in_sync_window=False,
                idempotency_class=IdempotencyClass.IDEMPOTENT,
                reversible=True,
                blast_radius_services=inc.blast_radius,
                autonomy_level=AutonomyLevel.L2 if body.approved else AutonomyLevel.L1,
                human_approved=body.approved,
            )
        )
        if safety.escalate or (not safety.allowed and safety.blocking_guard in {"human_recency", "emergency", "self_heal_ownership"} and not body.approved):
            store.append_history(HistoryEvent(f"EVT-{uuid.uuid4().hex[:8]}", inc.id, "action_refused", body.actor, now, safety.reason))
            raise AppApiError(ErrorCode.SAFETY_CHECK_FAILED, safety.reason, [{"guard": safety.blocking_guard, "incident_status": inc.status.value}])

        if not body.approved:
            raise AppApiError(ErrorCode.APPROVAL_REQUIRED, "Action requires human approval that has not been granted.", [{"required_role": "sre_or_platform_engineer", "incident_status": inc.status.value}])

        if inc.status not in {IncidentStatus.AWAITING_APPROVAL, IncidentStatus.PLANNING, IncidentStatus.EXECUTING}:
            raise AppApiError(ErrorCode.INVALID_STATE_TRANSITION, f"Cannot execute action from status {inc.status.value}.", [{"current_status": inc.status.value}])

        if inc.status != IncidentStatus.EXECUTING:
            transition_incident(inc, IncidentStatus.EXECUTING)
        with trace_stage("remediate.action", {"incident_id": incident_id, "action": body.action}):
            outcome = execute_idempotent_action(
                incident_id=incident_id,
                idempotency_key=body.idempotency_key,
                actor=body.actor,
                now_utc=now,
                applied_keys=applied,
                executor=lambda: {"action": body.action, "target": body.target, "status": "applied"},
                event_id=f"EVT-{uuid.uuid4().hex[:8]}",
            )
        store.save_idempotency_result(body.idempotency_key, outcome.result)
        store.append_history(outcome.history_event)
        transition_incident(inc, IncidentStatus.VERIFYING)
        store.save_incident(inc)
        store.enqueue_outbox(
            f"evt_{uuid.uuid4().hex[:12]}",
            "incident.updated",
            {"incident_id": inc.id, "status": inc.status.value, "request_id": _request_id(request)},
        )
        return _ok(request, {"replayed": False, "result": outcome.result})

    @v1.post(
        "/incidents/{incident_id}/closure",
        tags=["Incidents"],
        response_model=ApiResponse[ClosureDto],
        responses={404: {"model": ApiErrorResponse}, 409: {"model": ApiErrorResponse}},
        summary="Close a verified incident",
    )
    def close(
        incident_id: str,
        body: ClosureRequest,
        request: Request = None,  # type: ignore[assignment]
    ) -> dict[str, Any]:
        inc = store.get_incident(incident_id)
        if inc is None:
            raise AppApiError(ErrorCode.RESOURCE_NOT_FOUND, f"Unknown incident: {incident_id}", [{"entity": "incident", "id": incident_id}])
        history = store.get_history(incident_id)
        verified = any(e.event_type == "recovery_verified" for e in history)
        try:
            evt = close_incident(
                incident=inc,
                verification_recorded=verified,
                budget_consumed=body.budget_consumed,
                actor=body.actor,
                now_utc=datetime.now(UTC),
                event_id=f"EVT-{uuid.uuid4().hex[:8]}",
            )
        except ClosureRefusedError as exc:
            raise AppApiError(ErrorCode.VERIFICATION_FAILED, str(exc), [{"required_event": "recovery_verified"}]) from exc
        except InvalidTransitionError as exc:
            raise AppApiError(ErrorCode.INVALID_STATE_TRANSITION, str(exc), [{"current_status": inc.status.value}]) from exc
        store.save_incident(inc)
        store.append_history(evt)
        store.enqueue_outbox(
            f"evt_{uuid.uuid4().hex[:12]}",
            "incident.updated",
            {"incident_id": inc.id, "status": inc.status.value, "request_id": _request_id(request)},
        )
        return _ok(request, {"status": inc.status.value, "error_budget_consumed": inc.error_budget_consumed})

    @v1.get("/platform/status", tags=["Platform"], response_model=ApiResponse[dict[str, Any]], summary="Platform health & worker status")
    def platform_status(request: Request = None) -> dict[str, Any]:  # type: ignore[assignment]
        hb_age = store.get_worker_heartbeat_age_s()
        checks = getattr(app.state, "startup_checks", [])
        llm_check = next((c for c in checks if c.service == "LLM Provider"), None)
        otel_check = next((c for c in checks if c.service == "OTel Collector"), None)
        return _ok(
            request,
            {
                "instance_id": os.getenv("INSTANCE_ID", "api-1"),
                "autonomy": app.state.autonomy.value,
                "kill_switch_engaged": app.state.kill_switch_engaged,
                "worker_heartbeat_age_s": hb_age,
                "queue_depth": store.pending_outbox_count(),
                "collector_status": "healthy" if (otel_check is None or otel_check.connected) else "degraded",
                "llm_adapter_status": "healthy" if (llm_check and llm_check.connected) else "rules-fallback",
                "updated_at": utc_now_iso(),
            },
        )

    @v1.get("/alerts", tags=["Platform"], response_model=ApiResponse[list[dict[str, Any]]], summary="Get the 3 mandatory 14B platform alerts")
    def get_alerts(
        burn_1h: float = Query(default=0.7),
        burn_5m: float = Query(default=0.7),
        controller_reverted: bool = Query(default=False),
        request: Request = None,  # type: ignore[assignment]
    ) -> dict[str, Any]:
        hb_age = store.get_worker_heartbeat_age_s()
        alerts = evaluate_three_alerts(
            burn_1h=burn_1h,
            burn_5m=burn_5m,
            burn_threshold=14.4,
            worker_heartbeat_age_s=hb_age,
            worker_stall_threshold_s=60.0,
            controller_reverted=controller_reverted,
            now_iso=utc_now_iso(),
        )
        return _ok(
            request,
            [
                {
                    "id": a.id,
                    "name": a.name,
                    "severity": a.severity,
                    "state": a.state,
                    "condition": a.condition,
                    "recovery_condition": a.recovery_condition,
                    "window": a.window,
                    "evidence_id": a.evidence_id,
                    "fired_at": a.fired_at,
                }
                for a in alerts
            ],
        )

    @v1.get("/events", tags=["Platform"], summary="SSE stream backed by DB outbox (supports Last-Event-ID)")
    def stream_events(last_event_id: str | None = Header(default=None, alias="Last-Event-ID")) -> StreamingResponse:
        events = store.list_outbox_events(last_event_id=last_event_id, limit=50)

        def _gen():
            for ev in events:
                yield format_sse_event(ev)

        return StreamingResponse(_gen(), media_type="text/event-stream")

    @v1.post("/controls/kill-switch", tags=["Platform"], response_model=ApiResponse[dict[str, Any]], summary="Engage or release global kill switch")
    def set_kill_switch(body: KillSwitchRequest, request: Request = None) -> dict[str, Any]:  # type: ignore[assignment]
        app.state.kill_switch_engaged = body.engaged
        if body.engaged:
            app.state.autonomy = AutonomyLevel.L0
        return _ok(
            request,
            {
                "kill_switch_engaged": app.state.kill_switch_engaged,
                "autonomy": app.state.autonomy.value,
                "actor": body.actor,
            },
        )

    @v1.post("/controls/autonomy", tags=["Platform"], response_model=ApiResponse[dict[str, Any]], summary="Set autonomy level L0-L3")
    def set_autonomy(body: AutonomyRequest, request: Request = None) -> dict[str, Any]:  # type: ignore[assignment]
        if app.state.kill_switch_engaged and body.level != AutonomyLevel.L0:
            raise AppApiError(ErrorCode.POLICY_VIOLATION, "Cannot raise autonomy while kill switch is engaged.")
        app.state.autonomy = body.level
        return _ok(request, {"autonomy": app.state.autonomy.value, "actor": body.actor})

    @v1.post("/agent/runs", tags=["Platform"], response_model=ApiResponse[dict[str, Any]], summary="Run bounded agent with guardrails and trajectory")
    def start_agent_run(body: AgentRunRequest, request: Request = None) -> dict[str, Any]:  # type: ignore[assignment]
        inc = store.get_incident(body.incident_id)
        if inc is None:
            raise AppApiError(ErrorCode.RESOURCE_NOT_FOUND, f"Unknown incident: {body.incident_id}")
        if body.adapter == "fault":
            raw_outputs = FaultReplayReasoningAdapter().raw_outputs()
        else:
            raw_outputs = [
                json.dumps(
                    {
                        "incident_id": inc.id,
                        "ladder_level": "roll_back",
                        "action": "open_revert_pr",
                        "target": "DestinationRule/ledger-service",
                        "evidence": body.known_evidence_ids[:3],
                    }
                )
            ]
        with trace_stage("agent.run", {"incident_id": inc.id, "adapter": body.adapter}):
            res = run_bounded_agent(
                raw_outputs=raw_outputs,
                untrusted_texts=body.untrusted_texts,
                known_evidence_ids=set(body.known_evidence_ids),
                autonomy_level=app.state.autonomy,
                kill_switch_engaged=app.state.kill_switch_engaged,
                budget=AgentBudget(),
                executor=lambda act: f"executed:{act.get('action')}",
                halt_on_proposal=(body.adapter != "fault"),
            )
        return _ok(
            request,
            {
                "incident_id": inc.id,
                "adapter": body.adapter,
                "status": res.status,
                "autonomy_level": res.autonomy_level.value,
                "kill_switch_engaged": res.kill_switch_engaged,
                "injection_flags": res.injection_flags,
                "termination_reason": res.termination_reason,
                "trajectory": [
                    {
                        "step": s.step_number,
                        "tool": s.tool,
                        "reasoning_summary": s.reasoning_summary,
                        "result": s.result,
                        "guardrails": [{"layer": g.layer, "passed": g.passed, "reason": g.reason} for g in s.guardrail_decisions],
                    }
                    for s in res.trajectory
                ],
            },
        )

    app.include_router(v1)
    return app


app = create_app()
