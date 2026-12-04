from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone
from math import ceil
from pathlib import Path
from typing import Any

import yaml
from fastapi import APIRouter, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, PlainTextResponse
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
from cha_bagan.adapters.db import SqlAlchemyAuditStore
from cha_bagan.adapters.seed import seed_from_fixtures
from cha_bagan.domain.lifecycle import (
    ClosureRefusedError,
    InvalidTransitionError,
    close_incident,
    execute_idempotent_action,
    transition_incident,
)
from cha_bagan.domain.models import IncidentStatus

CONFIG_PATH = Path(__file__).resolve().parents[3] / "config" / "slo.yaml"

TAGS_METADATA = [
    {"name": "Health", "description": "Liveness, readiness, and Prometheus metrics endpoints."},
    {"name": "Configuration", "description": "Service directory and externalized SLO configuration."},
    {"name": "Incidents", "description": "IncidentCommand driving port: inspect, execute, and close incidents."},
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


class ActionExecutionDto(BaseModel):
    replayed: bool
    result: dict[str, Any]


class ClosureRequest(BaseModel):
    actor: str = Field(..., examples=["sre-demo"])
    budget_consumed: float = Field(default=0.0, ge=0.0, examples=[0.0164])


class ClosureDto(BaseModel):
    status: str
    error_budget_consumed: float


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
    db_url = database_url or os.getenv("DATABASE_URL", "sqlite:///./cha_bagan.db")
    store = SqlAlchemyAuditStore(db_url)
    if seed:
        seed_from_fixtures(store)

    app = FastAPI(
        title="CHA-BAGAN OPS AI",
        description="Standardized /api/v1 IncidentCommand REST API with {success, data, meta, error} response envelope.",
        version="1.0.0",
        openapi_tags=TAGS_METADATA,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
    )
    app.state.store = store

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

    @app.get(
        "/health/live",
        tags=["Health"],
        response_model=ApiResponse[HealthDto],
        summary="Liveness probe",
    )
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
        return _ok(request, {"status": "ready"})

    @app.get("/metrics", tags=["Health"], summary="Prometheus metrics exposition")
    def metrics() -> PlainTextResponse:
        count = len(store.list_incidents())
        return PlainTextResponse(f"# TYPE cha_bagan_incidents_total gauge\ncha_bagan_incidents_total {count}\n")

    v1 = APIRouter(prefix="/api/v1")

    @v1.get(
        "/services",
        tags=["Configuration"],
        response_model=ApiResponse[dict[str, Any]],
        summary="List edge-path and off-path services",
    )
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

    @v1.get(
        "/slo",
        tags=["Configuration"],
        response_model=ApiResponse[dict[str, Any]],
        summary="Get externalized SLO and burn-rate configuration",
    )
    def get_slo(request: Request = None) -> dict[str, Any]:  # type: ignore[assignment]
        return _ok(request, yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8")))

    @v1.get(
        "/incidents",
        tags=["Incidents"],
        response_model=ApiResponse[list[IncidentSummaryDto]],
        summary="List incidents (paginated)",
    )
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
            raise AppApiError(
                ErrorCode.RESOURCE_NOT_FOUND,
                f"Unknown incident: {incident_id}",
                details=[{"entity": "incident", "id": incident_id}],
            )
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

    @v1.get(
        "/history/{entity_id}",
        tags=["History"],
        response_model=ApiResponse[list[HistoryEventDto]],
        summary="Get decision and audit history for an entity",
    )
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
                "timestamp": e.timestamp.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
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
            raise AppApiError(
                ErrorCode.RESOURCE_NOT_FOUND,
                f"Unknown incident: {incident_id}",
                details=[{"entity": "incident", "id": incident_id}],
            )

        existing = store.get_idempotency_result(body.idempotency_key)
        applied: dict[str, dict[str, Any]] = {}
        if existing is not None:
            applied[body.idempotency_key] = existing
            outcome = execute_idempotent_action(
                incident_id=incident_id,
                idempotency_key=body.idempotency_key,
                actor=body.actor,
                now_utc=datetime.now(timezone.utc),
                applied_keys=applied,
                executor=lambda: {},
                event_id=f"EVT-{uuid.uuid4().hex[:8]}",
            )
            store.append_history(outcome.history_event)
            return _ok(request, {"replayed": True, "result": outcome.result})

        if not body.approved:
            raise AppApiError(
                ErrorCode.APPROVAL_REQUIRED,
                "Action requires human approval that has not been granted.",
                details=[{"required_role": "sre_or_platform_engineer", "incident_status": inc.status.value}],
            )

        if inc.status not in {IncidentStatus.AWAITING_APPROVAL, IncidentStatus.PLANNING, IncidentStatus.EXECUTING}:
            raise AppApiError(
                ErrorCode.INVALID_STATE_TRANSITION,
                f"Cannot execute action from status {inc.status.value}.",
                details=[{"current_status": inc.status.value}],
            )

        if inc.status != IncidentStatus.EXECUTING:
            transition_incident(inc, IncidentStatus.EXECUTING)
        outcome = execute_idempotent_action(
            incident_id=incident_id,
            idempotency_key=body.idempotency_key,
            actor=body.actor,
            now_utc=datetime.now(timezone.utc),
            applied_keys=applied,
            executor=lambda: {"action": body.action, "target": body.target, "status": "applied"},
            event_id=f"EVT-{uuid.uuid4().hex[:8]}",
        )
        store.save_idempotency_result(body.idempotency_key, outcome.result)
        store.append_history(outcome.history_event)
        transition_incident(inc, IncidentStatus.VERIFYING)
        store.save_incident(inc)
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
            raise AppApiError(
                ErrorCode.RESOURCE_NOT_FOUND,
                f"Unknown incident: {incident_id}",
                details=[{"entity": "incident", "id": incident_id}],
            )
        history = store.get_history(incident_id)
        verified = any(e.event_type == "recovery_verified" for e in history)
        try:
            evt = close_incident(
                incident=inc,
                verification_recorded=verified,
                budget_consumed=body.budget_consumed,
                actor=body.actor,
                now_utc=datetime.now(timezone.utc),
                event_id=f"EVT-{uuid.uuid4().hex[:8]}",
            )
        except ClosureRefusedError as exc:
            raise AppApiError(
                ErrorCode.VERIFICATION_FAILED,
                str(exc),
                details=[{"required_event": "recovery_verified"}],
            ) from exc
        except InvalidTransitionError as exc:
            raise AppApiError(
                ErrorCode.INVALID_STATE_TRANSITION,
                str(exc),
                details=[{"current_status": inc.status.value}],
            ) from exc
        store.save_incident(inc)
        store.append_history(evt)
        return _ok(
            request,
            {"status": inc.status.value, "error_budget_consumed": inc.error_budget_consumed},
        )

    app.include_router(v1)
    return app


app = create_app()
