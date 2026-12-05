from __future__ import annotations

import json
import os
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from functools import lru_cache
from math import ceil
from pathlib import Path
from typing import Any

import yaml
from fastapi import APIRouter, FastAPI, Header, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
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
from cha_bagan.adapters.autonomous import AutonomousOrchestrator
from cha_bagan.adapters.db import (
    SqlAlchemyAuditStore,
    compute_action_digest,
    load_database_url,
)
from cha_bagan.adapters.email_service import SmtpEmailService
from cha_bagan.adapters.rag import HybridKnowledgeIndex
from cha_bagan.adapters.reasoning import (
    DeterministicRulesReasoningAdapter,
    FaultReplayReasoningAdapter,
    GeminiReasoningAdapter,
)
from cha_bagan.adapters.repo_sandbox import default_custom_repo_source
from cha_bagan.adapters.seed import seed_from_fixtures
from cha_bagan.adapters.simulation import (
    SCENARIO_CATALOG,
    apply_simulated_remediation,
    infer_scenario_from_seed,
    scan_custom_repo_blueprint,
    start_simulation_run,
)
from cha_bagan.adapters.startup_checks import check_external_services
from cha_bagan.adapters.telemetry_meta import trace_stage
from cha_bagan.adapters.tool_dispatcher import TOPOLOGY_EDGES, ToolDispatcher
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
    Incident,
    IncidentStatus,
    RemediationPlan,
    Severity,
)
from cha_bagan.domain.observability import evaluate_three_alerts
from cha_bagan.domain.safety import LadderLevel, SafetyContext, evaluate_safety_chain
from cha_bagan.domain.verification import evaluate_recovery_state

CONFIG_PATH = Path(__file__).resolve().parents[3] / "config" / "slo.yaml"
AGENT_CONFIG_PATH = Path(__file__).resolve().parents[3] / "config" / "agent.yaml"

TAGS_METADATA = [
    {"name": "Health", "description": "Liveness, readiness, and Prometheus metrics endpoints."},
    {"name": "Configuration", "description": "Service directory, topology, and SLO configuration."},
    {"name": "Telemetry", "description": "Scoped observations and configuration revisions."},
    {"name": "Incidents", "description": "IncidentCommand driving port: inspect, attribute, plan, approve, execute, verify, close."},
    {"name": "History", "description": "Immutable decision and audit event log."},
    {"name": "Platform", "description": "Self-observability, alerts, SSE event stream, autonomy controls, and Gemini agent runs."},
    {"name": "Scenarios", "description": "Isolated simulation scenarios (zero answer leakage)."},
]


def format_sse_event(event: dict[str, Any]) -> str:
    return f"id: {event['id']}\nevent: {event['type']}\ndata: {json.dumps(event)}\n\n"


@lru_cache(maxsize=2)
def _load_slo_yaml() -> dict[str, Any]:
    return yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8")) or {}


@lru_cache(maxsize=2)
def _load_agent_budget() -> tuple[AgentBudget, float, int]:
    cfg = yaml.safe_load(AGENT_CONFIG_PATH.read_text(encoding="utf-8")).get("agent", {}) if AGENT_CONFIG_PATH.exists() else {}
    budget = AgentBudget(
        max_steps=int(cfg.get("max_steps", 12)),
        max_tool_calls=int(cfg.get("max_tool_calls", 30)),
        max_identical_plans=int(cfg.get("max_identical_plans", 2)),
        max_actions_per_hour=int(cfg.get("max_actions_per_hour", 3)),
    )
    return budget, float(cfg.get("wall_time_seconds", 300)), int(cfg.get("max_tokens", 60000))


def _allowed_origins() -> list[str]:
    raw = os.getenv("ALLOWED_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000")
    return [o.strip() for o in raw.split(",") if o.strip()]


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


class IncidentPatchRequest(BaseModel):
    severity: Severity | None = None
    severity_reason: str | None = None
    request_review: bool = False
    actor: str = Field(default="sre-demo")


class AttributionRequest(BaseModel):
    decision: str = Field(..., pattern="^(confirm|correct|decline)$")
    object_kind: str | None = None
    object_name: str | None = None
    field: str | None = None
    previous_value: str | None = None
    current_value: str | None = None
    change_event: str | None = None
    ruled_out: list[str] = Field(default_factory=list)
    actor: str = Field(default="sre-demo")
    rationale: str = ""


class PlanRequest(BaseModel):
    ladder_level: LadderLevel = Field(default=LadderLevel.ROLL_BACK)
    action: str = Field(default="roll_back")
    target: str
    idempotency_class: IdempotencyClass = Field(default=IdempotencyClass.IDEMPOTENT)
    reversibility: str = Field(default="reversible")
    self_heal_active: bool = Field(default=False)
    autonomy_level: AutonomyLevel = Field(default=AutonomyLevel.L1)
    actor: str = Field(default="platform-planner")


class ApprovalRequest(BaseModel):
    plan_id: str | None = None
    approval_id: str | None = None
    decision: str = Field(..., pattern="^(approve|approved|reject|rejected|escalate)$")
    actor: str = Field(default="sre-demo")
    rationale: str = ""


class VerificationRequest(BaseModel):
    actor: str = Field(default="slo-verifier")
    note: str = ""
    hold_seconds: int = Field(default=300, ge=0)


class ActionRequest(BaseModel):
    action: str = Field(default="roll_back")
    target: str
    actor: str = Field(default="sre-demo")
    idempotency_key: str
    plan_id: str | None = None
    dry_run: bool = Field(default=False)
    self_heal_active: bool = Field(default=False)


class ClosureRequest(BaseModel):
    actor: str = Field(default="sre-demo")
    budget_consumed: float = Field(default=0.0, ge=0.0)


class KillSwitchRequest(BaseModel):
    engaged: bool
    actor: str = Field(default="sre-operator")


class AutonomyRequest(BaseModel):
    level: AutonomyLevel | None = None
    autonomy: AutonomyLevel | None = None
    actor: str = Field(default="sre-operator")


class AgentRunRequest(BaseModel):
    incident_id: str
    adapter: str = Field(default="llm", pattern="^(llm|rules|fault)$")


class ScenarioRunRequest(BaseModel):
    seed_incident_id: str | None = None
    adapter: str = Field(default="llm", pattern="^(llm|rules|fault)$")
    auto_investigate: bool = Field(default=True)


class AutonomousConfigRequest(BaseModel):
    enabled: bool | None = None
    mode: str | None = Field(default=None, pattern="^(randomized|sequential|scheduled|manual)$")
    interval_seconds: float | None = Field(default=None, ge=1.0, le=3600.0)


class AutonomousTickRequest(BaseModel):
    emit_baseline: bool = True
    force_inject: bool = False
    scenario_id: str | None = None


class RepoScanRequest(BaseModel):
    repo_path_or_url: str | None = None
    branch: str | None = None
    autonomy: AutonomyLevel | None = None
    run_autonomous_cycle: bool = True


class SloPatchRequest(BaseModel):
    objective: float = Field(gt=0.5, lt=1.0)
    expected_version: int | None = Field(default=None, ge=0)
    actor: str = Field(default="sre-operator")


class RunFaultRequest(BaseModel):
    fault_type: str = Field(min_length=1, max_length=64)
    enabled: bool = Field(default=True)
    details: dict[str, Any] = Field(default_factory=dict)
    actor: str = Field(default="sre-operator")


def app_api_error_handler(request: Request, exc: AppApiError) -> JSONResponse:
    return _error_json(request, exc.status_code, exc.code, exc.message, exc.details)


def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    details = [
        {
            "field": ".".join(str(part) for part in err.get("loc", []) if part != "body") or "request",
            "issue": str(err.get("msg", "Invalid value")),
            "type": str(err.get("type", "validation_error")),
        }
        for err in exc.errors()
    ]
    return _error_json(request, 422, ErrorCode.VALIDATION_ERROR, "One or more fields failed validation.", details)


def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    code = ErrorCode.RESOURCE_NOT_FOUND if exc.status_code == 404 else ErrorCode.INVALID_REQUEST
    return _error_json(request, exc.status_code, code, str(exc.detail))


def unhandled_exception_handler(request: Request, _exc: Exception) -> JSONResponse:
    return _error_json(request, 500, ErrorCode.INTERNAL_SERVER_ERROR, "An unexpected internal server error occurred.")


def _stage_results_for_status(status: IncidentStatus) -> list[dict[str, Any]]:
    stages = ["Collect", "Observe", "Correlate", "Attribute", "Decide", "Remediate", "Verify", "Learn"]
    done_idx = {
        IncidentStatus.DETECTED: 2,
        IncidentStatus.ATTRIBUTING: 3,
        IncidentStatus.NEEDS_REVIEW: 3,
        IncidentStatus.ATTRIBUTED: 4,
        IncidentStatus.PLANNING: 5,
        IncidentStatus.AWAITING_APPROVAL: 5,
        IncidentStatus.EXECUTING: 6,
        IncidentStatus.VERIFYING: 7,
        IncidentStatus.RESOLVED: 8,
        IncidentStatus.ESCALATED: 5,
    }.get(status, 2)
    return [
        {"stage": s, "status": "done" if i < done_idx else ("held" if status in {IncidentStatus.AWAITING_APPROVAL, IncidentStatus.NEEDS_REVIEW, IncidentStatus.ESCALATED} and i == done_idx else "pending")}
        for i, s in enumerate(stages)
    ]


def _incident_summary_dto(
    inc: Incident,
    store: SqlAlchemyAuditStore | None = None,
    version: int = 1,
    has_sim: bool | None = None,
) -> dict[str, Any]:
    is_sim = has_sim if has_sim is not None else (store.get_simulation_run_for_incident(inc.id) is not None if store else False)
    primary = inc.blast_radius[0] if inc.blast_radius else "payments-api"
    expose_attr = inc.status not in {IncidentStatus.DETECTED, IncidentStatus.ATTRIBUTING}
    cause_text = (
        f"{inc.attributed_cause.get('object_kind', '')}/{inc.attributed_cause.get('object_name', '')}"
        if (expose_attr and isinstance(inc.attributed_cause, dict))
        else "Pending attribution"
    )
    return {
        "id": inc.id,
        "scenario_id": None if is_sim else (inc.attributed_cause.get("scenario_id") if expose_attr and isinstance(inc.attributed_cause, dict) else None),
        "summary": inc.summary,
        "severity": inc.severity.value if inc.severity != Severity.UNATTRIBUTED else "SEV-3",
        "severity_reason": inc.severity_reason,
        "status": inc.status.value,
        "review_status": "HUMAN_CONFIRMED" if inc.status in {IncidentStatus.EXECUTING, IncidentStatus.VERIFYING, IncidentStatus.RESOLVED} else ("PENDING_REVIEW" if inc.status in {IncidentStatus.AWAITING_APPROVAL, IncidentStatus.NEEDS_REVIEW} else "NONE"),
        "version": version,
        "primary_service": primary,
        "affected_route": "/v1/payments/charge",
        "cause_vs_symptom": cause_text,
        "owner": "platform-sre",
        "alert_count": max(1, len(inc.blast_radius)),
        "source": os.getenv("TELEMETRY_ADAPTER", "fixture"),
        "error_budget_consumed": inc.error_budget_consumed,
        "detected_at": "2026-12-03T20:00:00Z",
        "updated_at": utc_now_iso(),
    }


def _incident_detail_dto(
    inc: Incident,
    store: SqlAlchemyAuditStore,
    bundle: dict[str, Any] | None = None,
) -> dict[str, Any]:
    data = bundle if bundle is not None else store.get_incident_bundle(inc.id)
    if data is not None:
        settings = data["settings"]
        version = data["version"]
        has_sim = data["has_sim"]
        sim_id = data["sim_id"]
        plan = data["plan"]
        agent_run_id = data["agent_run_id"]
        saga_steps = data["saga_steps"]
        verification = data.get("verification")
    else:
        settings = store.get_platform_settings()
        version = 1
        has_sim = False
        sim_id = None
        plan = None
        agent_run_id = None
        saga_steps = []
        verification = None
    summary_dto = _incident_summary_dto(inc, version=version, has_sim=has_sim)

    expose_attr = inc.status not in {IncidentStatus.DETECTED, IncidentStatus.ATTRIBUTING}
    candidates = []
    if expose_attr and isinstance(inc.attributed_cause, dict):
        ac = inc.attributed_cause
        candidates.append(
            {
                "id": "CAND-01",
                "target_id": f"{ac.get('object_kind', 'Config')}/{ac.get('object_name', 'unknown')}",
                "object_kind": str(ac.get("object_kind", "Config")),
                "object_name": str(ac.get("object_name", "unknown")),
                "field": ac.get("field"),
                "previous_value": str(ac.get("previous_value")) if ac.get("previous_value") is not None else None,
                "current_value": str(ac.get("current_value")) if ac.get("current_value") is not None else None,
                "change_id": ac.get("change_event") or ac.get("change_id"),
                "mechanism": str(ac.get("failure_mode") or ac.get("mechanism") or "config_regression"),
                "confidence_band": "high" if ac.get("change_event") else "medium",
                "support_ids": list(ac.get("support_ids", [])),
                "contradict_ids": [],
                "ruled_out": list(ac.get("ruled_out", [])),
                "summary": inc.severity_reason,
            }
        )

    plan_dto = None
    if plan is not None:
        first_act = plan.actions[0] if plan.actions else {}
        plan_dto = {
            "id": plan.id,
            "version": 1,
            "ladder_level": plan.ladder_level,
            "action_type": str(first_act.get("action", "roll_back")),
            "target_id": str(first_act.get("target", "DestinationRule/ledger-service")),
            "arguments": first_act,
            "reversibility": plan.reversibility,
            "idempotency_class": plan.idempotency_class.value,
            "guard_outcomes": [],
        }

    return {
        **summary_dto,
        "run_id": sim_id if sim_id else f"RUN-{inc.id}",
        "autonomy": settings["autonomy"].value,
        "stage_results": _stage_results_for_status(inc.status),
        "slo": {
            "raw_sli": round(1.0 - inc.error_budget_consumed / 10.0, 4),
            "corrected_sli": round(1.0 - inc.error_budget_consumed / 10.0, 4),
            "numerator_good": 29900,
            "denominator_total": 30000,
            "burn_1h": 14.4 if inc.severity == Severity.SEV_1 else 2.0,
            "excluded_canary": 0,
            "excluded_shed": 0,
        },
        "impact": {
            "affected_journeys": ["Checkout Authorize"],
            "affected_routes": ["/v1/payments/charge"],
            "affected_pods": inc.blast_radius,
            "edge_error_rate": inc.error_budget_consumed,
            "internal_error_rate": inc.error_budget_consumed,
            "retry_attempts": 0,
            "failed_attempts": 0,
            "attempts_per_failed_request": 1.0,
            "load_amplification": 1.0,
        },
        "attribution": {
            "candidates": candidates,
            "evidence_gaps": [] if candidates else ["Awaiting agent tool investigation or operator review."],
            "review_question": "Inspect evidence and confirm candidate." if not candidates else None,
        },
        "plan": plan_dto,
        "actions": [
            {
                "id": s["id"],
                "idempotency_key": s["details"].get("idempotency_key", s["id"]),
                "action_type": s["action"],
                "target": s["details"].get("target", ""),
                "status": "executed" if s["status"] == "COMPLETED" else "pending",
                "dry_run": bool(s["details"].get("dry_run", False)),
                "executed_at": utc_now_iso(),
            }
            for s in saga_steps
        ],
        "verification": verification,
        "agent_run_id": agent_run_id,
        "permitted_commands": ["attribute", "plan", "approve", "execute", "verify", "close"],
        "attributed_cause": inc.attributed_cause if expose_attr else None,
        "blast_radius": inc.blast_radius,
        "error_budget_consumed": inc.error_budget_consumed,
        "error_budget_remaining": inc.error_budget_remaining,
    }


def _platform_status_dto(store: SqlAlchemyAuditStore, app: FastAPI) -> dict[str, Any]:
    snap = store.get_platform_status_snapshot()
    settings = snap["settings"]
    hb_age = snap["worker_heartbeat_age_s"]
    checks = getattr(app.state, "startup_checks", [])
    otel_check = next((c for c in checks if c.service == "OTel Collector"), None)
    gemini_configured = bool(os.getenv("GEMINI_API_KEY", "").strip())
    return {
        "mode": os.getenv("TELEMETRY_ADAPTER", "fixture"),
        "instance_id": os.getenv("INSTANCE_ID", "api-1"),
        "autonomy": settings["autonomy"].value,
        "kill_switch_engaged": settings["kill_switch_engaged"],
        "api_instances": [{"id": os.getenv("INSTANCE_ID", "api-1"), "status": "ready"}],
        "worker_heartbeat_age_s": hb_age if hb_age is not None else 0.0,
        "queue_depth": snap["queue_depth"],
        "collector_status": "healthy" if (otel_check is None or otel_check.connected) else "degraded",
        "llm_adapter_status": "healthy" if gemini_configured else "rules-fallback",
        "updated_at": settings["updated_at"],
    }


def create_app(
    database_url: str | None = None,
    seed: bool | None = None,
    gemini_client: Any = None,
    autonomous: bool | None = None,
) -> FastAPI:
    db_url = database_url or load_database_url()
    is_explicit = database_url is not None
    do_seed = seed if seed is not None else (os.getenv("AUTO_SEED_ON_STARTUP", "false").lower() == "true")
    store = SqlAlchemyAuditStore(db_url, create_schema=is_explicit)
    if is_explicit and do_seed:
        seed_from_fixtures(store)
    rag_index = HybridKnowledgeIndex()
    orchestrator = AutonomousOrchestrator(store, rag_index=rag_index, gemini_client=gemini_client)
    run_auto = autonomous if autonomous is not None else (not is_explicit and os.getenv("AUTONOMOUS_ENABLED", "true").lower() == "true")

    @asynccontextmanager
    async def lifespan(fastapi_app: FastAPI):  # type: ignore[no-untyped-def]
        checks = check_external_services(store)
        fastapi_app.state.startup_checks = checks
        db_check = next((c for c in checks if c.service == "PostgreSQL"), None)
        if db_check and not db_check.connected:
            raise RuntimeError(f"PostgreSQL connection failed on startup: {db_check.reason}")
        store.ensure_schema()
        store.get_platform_settings()
        store.get_autonomous_config()
        if do_seed:
            seed_from_fixtures(store)
        if run_auto:
            poll_s = float(os.getenv("AUTONOMOUS_POLL_SECONDS", "5"))
            orchestrator.start_background(poll_interval_s=poll_s)
        try:
            yield
        finally:
            if run_auto:
                orchestrator.stop_background()

    app = FastAPI(
        title="CHA-BAGAN OPS AI",
        description="Standardized /api/v1 IncidentCommand REST API with {success, data, meta, error} response envelope.",
        version="2.0.0",
        openapi_tags=TAGS_METADATA,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )
    app.state.store = store
    app.state.rag_index = rag_index
    app.state.gemini_client = gemini_client
    app.state.orchestrator = orchestrator

    app.add_middleware(
        CORSMiddleware,
        allow_origins=_allowed_origins(),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-Id"],
    )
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
            raise AppApiError(ErrorCode.SERVICE_UNAVAILABLE, f"Database readiness check failed: {type(exc).__name__}") from exc
        return _ok(request, {"status": "ready"})

    @app.get("/metrics", tags=["Health"], summary="Prometheus metrics exposition")
    def metrics() -> PlainTextResponse:
        inc_count, runs_count, q_depth = store.get_metrics_counts()
        text = (
            f"# TYPE cha_bagan_incidents_total gauge\ncha_bagan_incidents_total {inc_count}\n"
            f"# TYPE cha_bagan_agent_runs_total gauge\ncha_bagan_agent_runs_total {runs_count}\n"
            f"# TYPE cha_bagan_outbox_queue_depth gauge\ncha_bagan_outbox_queue_depth {q_depth}\n"
        )
        return PlainTextResponse(text)

    v1 = APIRouter(prefix="/api/v1")

    @v1.get("/services", tags=["Configuration"], response_model=ApiResponse[list[dict[str, Any]]], summary="List services")
    def list_services(request: Request = None) -> dict[str, Any]:  # type: ignore[assignment]
        cfg = _load_slo_yaml().get("slo", {})
        edge_set = set(cfg.get("edge_path_services", []))
        all_svcs = list(cfg.get("edge_path_services", [])) + list(cfg.get("off_path_services", []))
        slo_configs, obs_by_svc = store.get_slo_snapshot()
        default_obj = float(cfg.get("default_objective", 0.999))
        items = []
        for s in all_svcs:
            obs = obs_by_svc.get(s)
            obj = float(slo_configs.get(s, {}).get("objective", default_obj))
            err_budget = max(1e-6, 1.0 - obj)
            err = obs["error_rate"] if obs else 0.0002
            burn_1h = round(err / err_budget, 2)
            excluded = (obs["excluded_canary"] + obs["excluded_rl"] + obs["excluded_retries"]) if obs else 0
            items.append(
                {
                    "id": s,
                    "name": s,
                    "owner": f"team-{s.split('-')[0]}",
                    "tier": "edge" if s == cfg.get("edge_service") else ("core" if s in edge_set else "off-edge"),
                    "edge_member": s in edge_set,
                    "replicas_ready": 8,
                    "replicas_desired": 8,
                    "request_rate_rps": obs["rps"] if obs else (100.0 if s in edge_set else 15.0),
                    "user_visible_error_rate": round(err, 5),
                    "internal_error_rate": round(err, 5),
                    "burn_1h": burn_1h,
                    "burn_6h": round(burn_1h * 0.8, 2),
                    "excluded_count": excluded,
                    "readiness": "degraded" if burn_1h >= 2.0 else "ready",
                }
            )
        pag = PaginationMeta(page=1, page_size=len(items) or 1, total_items=len(items), total_pages=1, has_next=False, has_previous=False)
        return _ok(request, items, pagination=pag)

    @v1.get("/slo", tags=["Configuration"], response_model=ApiResponse[list[dict[str, Any]]], summary="Get computed SLOs")
    def get_slo(request: Request = None) -> dict[str, Any]:  # type: ignore[assignment]
        cfg = _load_slo_yaml()
        slo_cfg = cfg.get("slo", {})
        default_obj = float(slo_cfg.get("default_objective", 0.999))
        svcs = list(slo_cfg.get("edge_path_services", []))
        slo_configs, obs_by_svc = store.get_slo_snapshot()
        items = []
        for s in svcs:
            conf = slo_configs.get(s, {})
            objective = float(conf.get("objective", default_obj))
            version = int(conf.get("version", 1))
            obs = obs_by_svc.get(s)
            total = obs["total"] if obs else 30000
            good = obs["good"] if obs else round(total * 0.9998)
            raw_sli = round(good / total, 5)
            err_budget = max(1e-6, 1.0 - objective)
            burn_1h = round((1.0 - raw_sli) / err_budget, 2)
            rem_pct = round(max(0.0, min(100.0, (1.0 - ((1.0 - raw_sli) / err_budget) * 0.1) * 100.0)), 2)
            ex_canary = obs["excluded_canary"] if obs else 0
            ex_rl = obs["excluded_rl"] if obs else 0
            ex_retries = obs["excluded_retries"] if obs else 0
            items.append(
                {
                    "service_id": s,
                    "objective": objective,
                    "version": version,
                    "remaining_budget_pct": rem_pct,
                    "raw_sli": raw_sli,
                    "corrected_sli": raw_sli,
                    "numerator_good": good,
                    "denominator_total": total,
                    "exclusions": [
                        {"kind": "canary", "count": ex_canary, "counterfactual_sli": raw_sli},
                        {"kind": "mesh_rejected", "count": ex_rl, "counterfactual_sli": raw_sli},
                        {"kind": "retries", "count": ex_retries, "counterfactual_sli": raw_sli},
                    ],
                    "windows": [
                        {"window": "1h/5m", "burn_rate": burn_1h, "threshold": 14.4, "sufficient_data": True},
                        {"window": "6h/30m", "burn_rate": round(burn_1h * 0.8, 2), "threshold": 6.0, "sufficient_data": True},
                        {"window": "24h/2h", "burn_rate": round(burn_1h * 0.5, 2), "threshold": 3.0, "sufficient_data": True},
                        {"window": "3d/6h", "burn_rate": round(burn_1h * 0.3, 2), "threshold": 1.0, "sufficient_data": True},
                    ],
                }
            )
        pag = PaginationMeta(page=1, page_size=len(items) or 1, total_items=len(items), total_pages=1, has_next=False, has_previous=False)
        return _ok(request, items, pagination=pag)

    @v1.patch(
        "/slo/{service_id}",
        tags=["Configuration"],
        response_model=ApiResponse[dict[str, Any]],
        responses={404: {"model": ApiErrorResponse}, 409: {"model": ApiErrorResponse}},
        summary="Update SLO objective and config version",
    )
    def patch_slo(
        service_id: str,
        body: SloPatchRequest,
        request: Request = None,  # type: ignore[assignment]
    ) -> dict[str, Any]:
        slo_cfg = _load_slo_yaml().get("slo", {})
        known = set(slo_cfg.get("edge_path_services", [])) | set(slo_cfg.get("off_path_services", []))
        if service_id not in known:
            raise AppApiError(ErrorCode.RESOURCE_NOT_FOUND, f"Unknown service: {service_id}", [{"service_id": service_id}])
        try:
            updated = store.upsert_slo_config(
                service_id,
                objective=body.objective,
                expected_version=body.expected_version,
                actor=body.actor,
            )
        except ValueError as exc:
            raise AppApiError(ErrorCode.INVALID_STATE_TRANSITION, str(exc), [{"service_id": service_id}]) from exc
        store.append_history(
            HistoryEvent(
                f"EVT-{uuid.uuid4().hex[:8]}",
                service_id,
                "slo_config_updated",
                body.actor,
                datetime.now(UTC),
                f"Updated SLO objective for {service_id} to {body.objective} (v{updated['version']}).",
            )
        )
        return _ok(request, updated)

    @v1.get("/topology", tags=["Configuration"], response_model=ApiResponse[dict[str, Any]], summary="Get service topology graph")
    def get_topology(request: Request = None) -> dict[str, Any]:  # type: ignore[assignment]
        cfg = _load_slo_yaml().get("slo", {})
        edge_set = set(cfg.get("edge_path_services", []))
        svcs = list(cfg.get("edge_path_services", [])) + list(cfg.get("off_path_services", []))
        slo_configs, obs_by_svc = store.get_slo_snapshot()
        default_obj = float(cfg.get("default_objective", 0.999))
        nodes: list[dict[str, Any]] = []
        node_status: dict[str, str] = {}
        node_note: dict[str, str] = {}
        for s in svcs:
            obs = obs_by_svc.get(s)
            obj = float(slo_configs.get(s, {}).get("objective", default_obj))
            err_budget = max(1e-6, 1.0 - obj)
            err = obs["error_rate"] if obs else 0.0002
            burn = err / err_budget
            if obs and (obs.get("severity") == "SEV-1" or burn >= 14.4):
                st = "critical"
            elif obs and (obs.get("severity") == "SEV-2" or burn >= 2.0 or obs.get("excluded_canary", 0) > 0 or obs.get("excluded_rl", 0) > 0):
                st = "degraded"
            else:
                st = "healthy"
            node_status[s] = st
            if obs and obs.get("note"):
                node_note[s] = str(obs["note"])[:48]
            nodes.append(
                {
                    "id": s,
                    "label": s,
                    "tier": "edge" if s == cfg.get("edge_service") else ("core" if s in edge_set else "off-edge"),
                    "status": st,
                    "rps": obs["rps"] if obs else (100.0 if s in edge_set else 15.0),
                    "error_rate": round(err, 5),
                }
            )
        edges = []
        for i, e in enumerate(TOPOLOGY_EDGES, start=1):
            src, tgt = e["source"], e["target"]
            edge_impacted = node_status.get(tgt, "healthy") != "healthy" or (
                node_status.get(src, "healthy") != "healthy" and tgt in obs_by_svc
            )
            note = node_note.get(tgt) or (node_note.get(src) if node_status.get(tgt, "healthy") != "healthy" else None)
            edges.append(
                {
                    "id": f"EDGE-{i}",
                    "source": src,
                    "target": tgt,
                    "protocol": e["protocol"],
                    "rps": 80.0 if tgt in edge_set else 15.0,
                    "status": node_status.get(tgt, "healthy") if edge_impacted else "healthy",
                    "note": note if edge_impacted else None,
                }
            )
        return _ok(request, {"nodes": nodes, "edges": edges, "source": os.getenv("TELEMETRY_ADAPTER", "fixture")})

    @v1.get("/observations", tags=["Telemetry"], response_model=ApiResponse[list[dict[str, Any]]], summary="List observations")
    def list_observations(
        service: str | None = None,
        kind: str | None = None,
        run_id: str | None = None,
        limit: int = Query(default=50, ge=1, le=200),
        request: Request = None,  # type: ignore[assignment]
    ) -> dict[str, Any]:
        raw = store.list_observations(service=service, kind=kind, run_id=run_id, phase="pre_action", limit=limit + 1)
        has_next = len(raw) > limit
        sliced = raw[:limit]
        items = [
            {
                "id": r["id"],
                "kind": r["kind"],
                "service": r["service"],
                "timestamp": r["timestamp"],
                "summary": str(r["payload"].get("message") or r["payload"].get("name") or f"{r['kind']} on {r['service']}"),
                "query_text": f"service={r['service']} kind={r['kind']}",
                "attributes": {k: v for k, v in r["payload"].items() if isinstance(v, (str, int, float, bool))},
                "trace_id": r["payload"].get("trace_id"),
            }
            for r in sliced
        ]
        pag = PaginationMeta(
            page_size=limit,
            has_next=has_next,
            has_previous=False,
            next_cursor=sliced[-1]["id"] if has_next and sliced else None,
        )
        return _ok(request, items, pagination=pag)

    @v1.get("/revisions", tags=["Telemetry"], response_model=ApiResponse[list[dict[str, Any]]], summary="List config revisions")
    def list_revisions(
        object_name: str | None = None,
        source: str | None = None,
        limit: int = Query(default=50, ge=1, le=200),
        request: Request = None,  # type: ignore[assignment]
    ) -> dict[str, Any]:
        rows = store.list_revisions_meta(source=source, object_name=object_name, limit=limit + 1)
        has_next = len(rows) > limit
        sliced = rows[:limit]
        items = [
            {
                "id": r["id"],
                "source": r["source"],
                "object_kind": r["object_kind"],
                "object_name": r["object_name"],
                "author": r["author"],
                "merged_by": None,
                "committed_at": r["committed_at"],
                "merged_at": r["committed_at"],
                "synced_at": r["committed_at"],
                "is_emergency": r["is_emergency"],
                "change_record": r["commit_sha"],
                "message": r["message"],
                "diff_before": f"{r['field_name']}: {r['previous_value']}",
                "diff_after": f"{r['field_name']}: {r['current_value']}",
            }
            for r in sliced
        ]
        pag = PaginationMeta(
            page_size=limit,
            has_next=has_next,
            has_previous=False,
            next_cursor=sliced[-1]["id"] if has_next and sliced else None,
        )
        return _ok(request, items, pagination=pag)

    @v1.get("/incidents", tags=["Incidents"], response_model=ApiResponse[list[dict[str, Any]]], summary="List incidents")
    def list_incidents(
        severity: str | None = None,
        status: str | None = None,
        service: str | None = None,
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=20, ge=1, le=100),
        request: Request = None,  # type: ignore[assignment]
    ) -> dict[str, Any]:
        eff_page = page if isinstance(page, int) else 1
        eff_size = page_size if isinstance(page_size, int) else 20
        page_data = store.list_incidents_page(
            severity=severity,
            status=status,
            service=service,
            page=eff_page,
            page_size=eff_size,
        )
        sliced = [_incident_summary_dto(inc, version=ver, has_sim=has_sim) for inc, ver, has_sim in page_data["items"]]
        total = page_data["total"]
        total_pages = max(1, ceil(total / eff_size)) if total else 0
        pag = PaginationMeta(
            page=eff_page,
            page_size=eff_size,
            total_items=total,
            total_pages=total_pages,
            has_next=eff_page < total_pages,
            has_previous=eff_page > 1,
        )
        return _ok(request, sliced, pagination=pag)

    @v1.get(
        "/incidents/{incident_id}",
        tags=["Incidents"],
        response_model=ApiResponse[dict[str, Any]],
        responses={404: {"model": ApiErrorResponse}},
        summary="Get incident details",
    )
    def get_incident(incident_id: str, request: Request = None) -> dict[str, Any]:  # type: ignore[assignment]
        bundle = store.get_incident_bundle(incident_id)
        if bundle is None:
            raise AppApiError(ErrorCode.INCIDENT_NOT_FOUND, f"Unknown incident: {incident_id}", [{"entity": "incident", "id": incident_id}])
        return _ok(request, _incident_detail_dto(bundle["incident"], store, bundle=bundle))

    @v1.patch(
        "/incidents/{incident_id}",
        tags=["Incidents"],
        response_model=ApiResponse[dict[str, Any]],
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
            raise AppApiError(ErrorCode.INCIDENT_NOT_FOUND, f"Unknown incident: {incident_id}", [{"entity": "incident", "id": incident_id}])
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
        return _ok(request, _incident_detail_dto(inc, store))

    @v1.post(
        "/incidents/{incident_id}/attribution",
        tags=["Incidents"],
        response_model=ApiResponse[dict[str, Any]],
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
            raise AppApiError(ErrorCode.INCIDENT_NOT_FOUND, f"Unknown incident: {incident_id}", [{"entity": "incident", "id": incident_id}])
        now = datetime.now(UTC)
        original_cause = dict(inc.attributed_cause) if inc.attributed_cause else None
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
            new_cause = {
                "object_kind": body.object_kind,
                "object_name": body.object_name,
                "field": body.field,
                "previous_value": body.previous_value,
                "current_value": body.current_value,
                "change_event": body.change_event,
                "ruled_out": body.ruled_out,
            }
            inc.attributed_cause = new_cause
            if body.decision == "correct":
                store.save_correction(
                    {
                        "id": f"CORR-{uuid.uuid4().hex[:8]}",
                        "incident_id": inc.id,
                        "original_cause": original_cause,
                        "corrected_cause": new_cause,
                        "evidence_ids": [],
                        "actor": body.actor,
                        "rationale": body.rationale or "Operator corrected attribution.",
                    }
                )
            if inc.status in {IncidentStatus.DETECTED, IncidentStatus.NEEDS_REVIEW}:
                transition_incident(inc, IncidentStatus.ATTRIBUTING)
            if inc.status == IncidentStatus.ATTRIBUTING:
                transition_incident(inc, IncidentStatus.ATTRIBUTED)
            store.append_history(HistoryEvent(f"EVT-{uuid.uuid4().hex[:8]}", inc.id, "cause_attributed", body.actor, now, f"{body.object_kind}/{body.object_name}.{body.field} ({body.change_event})"))
        store.save_incident(inc)
        return _ok(request, _incident_detail_dto(inc, store))

    @v1.get("/approvals", tags=["Incidents"], response_model=ApiResponse[list[dict[str, Any]]], summary="List remediation approvals")
    def list_approvals(request: Request = None) -> dict[str, Any]:  # type: ignore[assignment]
        plans = store.list_all_plans()
        items = [
            {
                "id": p["id"],
                "incident_id": p["incident_id"],
                "plan_id": p["id"],
                "plan_version": p["version"],
                "action_digest": p["action_digest"],
                "target": p["actions"][0].get("target", "DestinationRule/ledger-service") if p["actions"] else "unknown",
                "action_type": p["actions"][0].get("action", "roll_back") if p["actions"] else "roll_back",
                "risk_level": "blocked" if p["approval_state"] == "ESCALATED" else ("low" if not p["requires_approval"] else "medium"),
                "required_role": "sre_or_platform_engineer",
                "status": "approved" if p["approval_state"] in {"APPROVED", "AUTO_APPROVED"} else ("rejected" if p["approval_state"] == "REJECTED" else ("blocked" if p["approval_state"] == "ESCALATED" else "pending")),
                "block_reason": p.get("rationale") if p["approval_state"] == "ESCALATED" else None,
                "requested_at": utc_now_iso(),
            }
            for p in plans
        ]
        pag = PaginationMeta(page=1, page_size=len(items) or 1, total_items=len(items), total_pages=1, has_next=False, has_previous=False)
        return _ok(request, items, pagination=pag)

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
            raise AppApiError(ErrorCode.INCIDENT_NOT_FOUND, f"Unknown incident: {incident_id}", [{"entity": "incident", "id": incident_id}])
        if inc.status == IncidentStatus.ATTRIBUTED:
            transition_incident(inc, IncidentStatus.PLANNING)
        elif inc.status != IncidentStatus.PLANNING:
            raise AppApiError(ErrorCode.INVALID_STATE_TRANSITION, f"Cannot create plan from {inc.status.value}.", [{"current_status": inc.status.value}])

        now = datetime.now(UTC)
        sim = store.get_simulation_run_for_incident(inc.id)
        revs = store.list_revisions(run_id=sim["id"] if sim else None, limit=5)
        self_heal = body.self_heal_active or bool(sim and sim["controller_state"].get("self_heal_active"))
        safety = evaluate_safety_chain(
            SafetyContext(
                now_utc=now,
                revision=revs[0] if revs else None,
                self_heal_active=self_heal,
                in_sync_window=bool(sim and sim["controller_state"].get("in_sync_window")),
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
        store.save_plan(plan, rationale=safety.reason)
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
                "action_digest": compute_action_digest(plan.actions, plan.ladder_level),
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
            raise AppApiError(ErrorCode.INCIDENT_NOT_FOUND, f"Unknown incident: {incident_id}", [{"entity": "incident", "id": incident_id}])
        target_plan_id = body.plan_id or body.approval_id
        plan = store.get_latest_plan(incident_id)
        if plan is None:
            raise AppApiError(ErrorCode.APPROVAL_NOT_FOUND, f"No plan found for incident: {incident_id}", [{"incident_id": incident_id}])
        if target_plan_id and plan.id != target_plan_id:
            existing_row = store.get_plan_row(target_plan_id)
            if existing_row and existing_row["incident_id"] == incident_id:
                raise AppApiError(
                    ErrorCode.INVALID_STATE_TRANSITION,
                    f"Plan {target_plan_id} (v{existing_row['version']}) was superseded by {plan.id} (v{plan.version}).",
                    [{"plan_id": target_plan_id, "latest_plan_id": plan.id}],
                    status_code=409,
                )
            raise AppApiError(ErrorCode.APPROVAL_NOT_FOUND, f"Unknown plan/approval: {target_plan_id}", [{"plan_id": target_plan_id}])
        if plan.approval_state == "ESCALATED":
            raise AppApiError(ErrorCode.POLICY_BLOCKED_CONFLICT, "Blocked controller conflict cannot be approved; use GitOps PR workflow.")

        now = datetime.now(UTC)
        dec = body.decision.lower()
        if dec in {"approve", "approved"}:
            if inc.status == IncidentStatus.AWAITING_APPROVAL:
                transition_incident(inc, IncidentStatus.EXECUTING)
            plan.approval_state = "APPROVED"
            store.save_plan(plan, approved_by=body.actor, rationale=body.rationale)
            store.append_history(HistoryEvent(f"EVT-{uuid.uuid4().hex[:8]}", inc.id, "approval_approved", body.actor, now, body.rationale or f"Approved {plan.id}."))
        elif dec in {"reject", "rejected"}:
            if inc.status == IncidentStatus.AWAITING_APPROVAL:
                transition_incident(inc, IncidentStatus.NEEDS_REVIEW)
            plan.approval_state = "REJECTED"
            store.save_plan(plan, approved_by=body.actor, rationale=body.rationale)
            store.append_history(HistoryEvent(f"EVT-{uuid.uuid4().hex[:8]}", inc.id, "action_refused", body.actor, now, body.rationale or "Plan rejected."))
        else:
            if inc.status in {IncidentStatus.PLANNING, IncidentStatus.AWAITING_APPROVAL, IncidentStatus.EXECUTING, IncidentStatus.VERIFYING}:
                transition_incident(inc, IncidentStatus.ESCALATED)
            plan.approval_state = "ESCALATED"
            store.save_plan(plan, approved_by=body.actor, rationale=body.rationale)
            store.append_history(HistoryEvent(f"EVT-{uuid.uuid4().hex[:8]}", inc.id, "incident_escalated", body.actor, now, body.rationale or "Escalated."))
        store.save_incident(inc)
        return _ok(
            request,
            {
                "status": plan.approval_state.lower(),
                "approval_id": plan.id,
                "plan_id": plan.id,
                "approval_state": plan.approval_state,
                "incident_status": inc.status.value,
            },
        )

    @v1.post(
        "/incidents/{incident_id}/actions",
        tags=["Incidents"],
        response_model=ApiResponse[dict[str, Any]],
        responses={404: {"model": ApiErrorResponse}, 409: {"model": ApiErrorResponse}},
        summary="Execute a DB-approved remediation action (idempotent)",
    )
    def execute_action(
        incident_id: str,
        body: ActionRequest,
        request: Request = None,  # type: ignore[assignment]
    ) -> dict[str, Any]:
        inc = store.get_incident(incident_id)
        if inc is None:
            raise AppApiError(ErrorCode.INCIDENT_NOT_FOUND, f"Unknown incident: {incident_id}", [{"entity": "incident", "id": incident_id}])

        existing = store.get_idempotency_result(body.idempotency_key)
        req_digest = compute_action_digest([{"action": body.action, "target": body.target}], body.action)
        if existing is not None:
            if existing.get("action") != body.action or existing.get("target") != body.target:
                raise AppApiError(ErrorCode.IDEMPOTENCY_CONFLICT, f"Idempotency key '{body.idempotency_key}' already bound to different action payload.")
            applied = {body.idempotency_key: existing}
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
            return _ok(request, {"action_id": existing.get("action_id", "ACT-REPLAY"), "status": "replayed", "replayed": True, "result": outcome.result})

        settings = store.get_platform_settings()
        if settings["kill_switch_engaged"] or settings["autonomy"] == AutonomyLevel.L0:
            raise AppApiError(ErrorCode.KILL_SWITCH_ACTIVE, "Global kill switch is engaged (autonomy L0); action execution refused.")

        budget, _, _ = _load_agent_budget()
        now = datetime.now(UTC)
        if store.actions_in_last_hour(now) >= budget.max_actions_per_hour:
            raise AppApiError(ErrorCode.RATE_LIMIT_EXCEEDED, "Platform action budget per hour exceeded.")

        plan_row = store.get_plan_row(body.plan_id) if body.plan_id else None
        if plan_row is None:
            latest = store.get_latest_plan(incident_id)
            plan_row = store.get_plan_row(latest.id) if latest else None

        is_db_approved = bool(plan_row and plan_row["approval_state"] in {"APPROVED", "AUTO_APPROVED"})
        sim = store.get_simulation_run_for_incident(incident_id)
        revs = store.list_revisions(run_id=sim["id"] if sim else None, limit=5)
        self_heal = body.self_heal_active or bool(sim and sim["controller_state"].get("self_heal_active"))
        safety = evaluate_safety_chain(
            SafetyContext(
                now_utc=now,
                revision=revs[0] if revs else None,
                self_heal_active=self_heal,
                in_sync_window=bool(sim and sim["controller_state"].get("in_sync_window")),
                idempotency_class=IdempotencyClass.IDEMPOTENT,
                reversible=True,
                blast_radius_services=inc.blast_radius,
                autonomy_level=settings["autonomy"],
                human_approved=is_db_approved,
            )
        )
        if safety.escalate or (not safety.allowed and safety.blocking_guard in {"human_recency", "emergency", "self_heal_ownership"} and not is_db_approved):
            store.append_history(HistoryEvent(f"EVT-{uuid.uuid4().hex[:8]}", inc.id, "action_refused", body.actor, now, safety.reason))
            raise AppApiError(ErrorCode.SAFETY_CHECK_FAILED, safety.reason, [{"guard": safety.blocking_guard}])

        if not is_db_approved and not body.dry_run:
            raise AppApiError(ErrorCode.APPROVAL_REQUIRED, "Action requires a persisted approved remediation plan.")

        if inc.status not in {IncidentStatus.AWAITING_APPROVAL, IncidentStatus.PLANNING, IncidentStatus.EXECUTING}:
            raise AppApiError(ErrorCode.INVALID_STATE_TRANSITION, f"Cannot execute action from status {inc.status.value}.")

        if body.dry_run:
            return _ok(request, {"action_id": f"DRY-{uuid.uuid4().hex[:6]}", "status": "dry_run_ok", "replayed": False, "result": {"dry_run": True, "action": body.action, "target": body.target, "digest": req_digest}})

        if inc.status != IncidentStatus.EXECUTING:
            transition_incident(inc, IncidentStatus.EXECUTING)

        act_id = f"ACT-{uuid.uuid4().hex[:6]}"
        plan_acts = list(plan_row.get("actions") or []) if plan_row else []
        code_patch = plan_acts[0].get("code_patch") if plan_acts and isinstance(plan_acts[0], dict) else None
        try:
            sim_transition = (
                apply_simulated_remediation(
                    store,
                    sim,
                    action=body.action,
                    target=body.target,
                    actor=body.actor,
                    now_utc=now,
                    code_patch=code_patch,
                )
                if sim is not None
                else None
            )
        except ValueError as exc:
            raise AppApiError(ErrorCode.INVALID_STATE_TRANSITION, str(exc), status_code=409) from exc
        git_pr = sim_transition.get("git_pr") if sim_transition else None
        unified_diff = (git_pr or {}).get("unified_diff") or ((code_patch or {}).get("unified_diff"))
        with trace_stage("remediate.action", {"incident_id": incident_id, "action": body.action}):
            outcome = execute_idempotent_action(
                incident_id=incident_id,
                idempotency_key=body.idempotency_key,
                actor=body.actor,
                now_utc=now,
                applied_keys={},
                executor=lambda: {
                    "action_id": act_id,
                    "action": body.action,
                    "target": body.target,
                    "status": "applied",
                    "digest": req_digest,
                    "git_pr": git_pr,
                    "unified_diff": unified_diff,
                },
                event_id=f"EVT-{uuid.uuid4().hex[:8]}",
            )
        store.save_idempotency_result(body.idempotency_key, outcome.result)
        store.save_saga_step(
            {
                "id": f"SAGA-{uuid.uuid4().hex[:6]}",
                "incident_id": inc.id,
                "plan_id": plan_row["id"] if plan_row else "DIRECT",
                "step_order": 1,
                "action": body.action,
                "status": "COMPLETED",
                "details": {
                    "idempotency_key": body.idempotency_key,
                    "target": body.target,
                    "digest": req_digest,
                    "git_pr": git_pr,
                    "remediation_mode": (git_pr or {}).get("remediation_mode", "local_git_merge"),
                    "deployed_sha": (git_pr or {}).get("deployed_sha"),
                    "previous_sha": (git_pr or {}).get("previous_sha"),
                    "unified_diff": unified_diff,
                    "validation": (code_patch or {}).get("validation"),
                },
            }
        )
        store.append_history(outcome.history_event)
        transition_incident(inc, IncidentStatus.VERIFYING)
        store.save_incident(inc)
        store.enqueue_outbox(
            f"evt_{uuid.uuid4().hex[:12]}",
            "incident.updated",
            {"incident_id": inc.id, "status": inc.status.value, "request_id": _request_id(request)},
        )
        return _ok(request, {"action_id": act_id, "status": "executed", "replayed": False, "result": outcome.result})

    @v1.post(
        "/incidents/{incident_id}/verification",
        tags=["Incidents"],
        response_model=ApiResponse[dict[str, Any]],
        responses={404: {"model": ApiErrorResponse}, 409: {"model": ApiErrorResponse}, 503: {"model": ApiErrorResponse}},
        summary="Independently evaluate recovery from post-action telemetry",
    )
    def post_verification(
        incident_id: str,
        body: VerificationRequest,
        request: Request = None,  # type: ignore[assignment]
    ) -> dict[str, Any]:
        inc = store.get_incident(incident_id)
        if inc is None:
            raise AppApiError(ErrorCode.INCIDENT_NOT_FOUND, f"Unknown incident: {incident_id}")
        if inc.status != IncidentStatus.VERIFYING:
            raise AppApiError(ErrorCode.INVALID_STATE_TRANSITION, f"Cannot verify from status {inc.status.value}.")

        sim = store.get_simulation_run_for_incident(incident_id)
        post_obs = store.list_observations(run_id=sim["id"] if sim else None, phase="post_action", limit=20)
        if not post_obs:
            raise AppApiError(ErrorCode.TELEMETRY_UNAVAILABLE, "No post-action observations recorded to verify recovery.")

        latest = post_obs[-1]["payload"]
        err_rate = float(latest.get("value", 0.05))
        cause_removed = bool(latest.get("cause_removed", True))
        retry_ratio = float(latest.get("retry_ratio", 0.0))
        rec = evaluate_recovery_state(
            desired_live_reverted=cause_removed,
            sli_recovered=(err_rate <= 0.001),
            retry_ratio=retry_ratio,
            hold_minutes_elapsed=max(0, body.hold_seconds // 60),
            required_hold_minutes=5,
        )
        now = datetime.now(UTC)
        recovered = rec.cause_removed and rec.symptom_resolved and rec.hold_satisfied
        should_escalate = rec.metastable_retry_storm or not rec.cause_removed
        if recovered:
            store.append_history(HistoryEvent(f"EVT-{uuid.uuid4().hex[:8]}", inc.id, "recovery_verified", body.actor, now, rec.summary))
        else:
            next_status = IncidentStatus.ESCALATED if should_escalate else IncidentStatus.PLANNING
            transition_incident(inc, next_status)
            store.save_incident(inc)
            store.append_history(HistoryEvent(f"EVT-{uuid.uuid4().hex[:8]}", inc.id, "incident_escalated" if should_escalate else "action_refused", body.actor, now, rec.summary))
        store.save_verification_result(
            {
                "id": f"VER-{uuid.uuid4().hex[:8]}",
                "incident_id": inc.id,
                "recovered": recovered,
                "cause_removed": rec.cause_removed,
                "symptom_resolved": rec.symptom_resolved,
                "hold_satisfied": rec.hold_satisfied,
                "metastable_retry_storm": rec.metastable_retry_storm,
                "proposed_next_step": rec.proposed_next_step,
                "summary": rec.summary,
                "verified_by": body.actor,
                "created_at": now,
            }
        )
        return _ok(
            request,
            {
                "recovered": recovered,
                "cause_removed": rec.cause_removed,
                "symptom_resolved": rec.symptom_resolved,
                "hold_satisfied": rec.hold_satisfied,
                "metastable_retry_storm": rec.metastable_retry_storm,
                "proposed_next_step": rec.proposed_next_step,
                "escalated": should_escalate,
                "summary": rec.summary,
                "incident_status": inc.status.value,
            },
        )

    @v1.post(
        "/incidents/{incident_id}/closure",
        tags=["Incidents"],
        response_model=ApiResponse[dict[str, Any]],
        responses={404: {"model": ApiErrorResponse}, 409: {"model": ApiErrorResponse}},
        summary="Close a verified incident",
    )
    def close(incident_id: str, body: ClosureRequest, request: Request = None) -> dict[str, Any]:  # type: ignore[assignment]
        inc = store.get_incident(incident_id)
        if inc is None:
            raise AppApiError(ErrorCode.INCIDENT_NOT_FOUND, f"Unknown incident: {incident_id}")
        verified = any(e.event_type == "recovery_verified" for e in store.get_history(incident_id))
        try:
            evt = close_incident(incident=inc, verification_recorded=verified, budget_consumed=body.budget_consumed, actor=body.actor, now_utc=datetime.now(UTC), event_id=f"EVT-{uuid.uuid4().hex[:8]}")
        except ClosureRefusedError as exc:
            raise AppApiError(ErrorCode.VERIFICATION_FAILED, str(exc), [{"required_event": "recovery_verified"}]) from exc
        except InvalidTransitionError as exc:
            raise AppApiError(ErrorCode.INVALID_STATE_TRANSITION, str(exc), [{"current_status": inc.status.value}]) from exc
        store.save_incident(inc)
        store.append_history(evt)
        store.enqueue_outbox(f"evt_{uuid.uuid4().hex[:12]}", "incident.updated", {"incident_id": inc.id, "status": inc.status.value, "request_id": _request_id(request)})
        return _ok(request, {"status": inc.status.value, "error_budget_consumed": inc.error_budget_consumed})

    @v1.post("/incidents/{incident_id}/reopen", tags=["Incidents"], response_model=ApiResponse[dict[str, Any]], summary="Reopen a resolved incident")
    def reopen_incident(incident_id: str, actor: str = "sre-demo", request: Request = None) -> dict[str, Any]:  # type: ignore[assignment]
        inc = store.get_incident(incident_id)
        if inc is None:
            raise AppApiError(ErrorCode.INCIDENT_NOT_FOUND, f"Unknown incident: {incident_id}")
        try:
            transition_incident(inc, IncidentStatus.ATTRIBUTING)
        except InvalidTransitionError as exc:
            raise AppApiError(ErrorCode.INVALID_STATE_TRANSITION, str(exc)) from exc
        store.save_incident(inc)
        store.append_history(HistoryEvent(f"EVT-{uuid.uuid4().hex[:8]}", inc.id, "incident_reopened", actor, datetime.now(UTC), "Incident reopened for re-attribution."))
        return _ok(request, _incident_detail_dto(inc, store))

    @v1.post("/incidents/{incident_id}/resume", tags=["Incidents"], response_model=ApiResponse[dict[str, Any]], summary="Resume escalated incident")
    def resume_incident(incident_id: str, actor: str = "sre-demo", request: Request = None) -> dict[str, Any]:  # type: ignore[assignment]
        inc = store.get_incident(incident_id)
        if inc is None:
            raise AppApiError(ErrorCode.INCIDENT_NOT_FOUND, f"Unknown incident: {incident_id}")
        try:
            transition_incident(inc, IncidentStatus.PLANNING)
        except InvalidTransitionError as exc:
            raise AppApiError(ErrorCode.INVALID_STATE_TRANSITION, str(exc)) from exc
        store.save_incident(inc)
        store.append_history(HistoryEvent(f"EVT-{uuid.uuid4().hex[:8]}", inc.id, "incident_resumed", actor, datetime.now(UTC), "Resumed from ESCALATED to PLANNING."))
        return _ok(request, _incident_detail_dto(inc, store))

    @v1.get("/history/{entity_id}", tags=["History"], response_model=ApiResponse[list[dict[str, Any]]], summary="Get entity history")
    def get_history(
        entity_id: str,
        limit: int = Query(default=50, ge=1, le=200),
        request: Request = None,  # type: ignore[assignment]
    ) -> dict[str, Any]:
        eff_limit = limit if isinstance(limit, int) else 50
        events, total_items, next_cursor = store.get_history_page(entity_id, limit=eff_limit)
        items = [
            {
                "id": e.id,
                "entity_id": e.entity_id,
                "event_type": e.event_type,
                "actor": e.actor,
                "timestamp": e.timestamp.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "summary": e.note,
                "evidence_ids": [],
            }
            for e in events
        ]
        pag = PaginationMeta(
            page_size=eff_limit,
            total_items=total_items,
            has_next=next_cursor is not None,
            has_previous=False,
            next_cursor=next_cursor,
        )
        return _ok(request, items, pagination=pag)

    @v1.get("/platform/status", tags=["Platform"], response_model=ApiResponse[dict[str, Any]], summary="Platform health & worker status")
    def platform_status(request: Request = None) -> dict[str, Any]:  # type: ignore[assignment]
        return _ok(request, _platform_status_dto(store, app))

    @v1.get("/alerts", tags=["Platform"], response_model=ApiResponse[list[dict[str, Any]]], summary="Get the 3 mandatory 14B platform alerts")
    def get_alerts(
        burn_1h: float | None = None,
        burn_5m: float | None = None,
        controller_reverted: bool | None = None,
        request: Request = None,  # type: ignore[assignment]
    ) -> dict[str, Any]:
        slo_configs, obs_by_svc = store.get_slo_snapshot()
        default_obj = float(_load_slo_yaml().get("slo", {}).get("default_objective", 0.999))
        if obs_by_svc:
            peak_burn = round(
                max(
                    obs["error_rate"] / max(1e-6, 1.0 - float(slo_configs.get(svc, {}).get("objective", default_obj)))
                    for svc, obs in obs_by_svc.items()
                ),
                2,
            )
        else:
            peak_burn = 0.2
        eff_burn_1h = peak_burn if burn_1h is None else burn_1h
        eff_burn_5m = peak_burn if burn_5m is None else burn_5m
        if controller_reverted is None:
            active_sims = store.list_simulations_by_status(["ACTIVE", "MONITORING"], limit=20)
            eff_reverted = any(
                bool((s.get("controller_state") or {}).get("self_heal_active"))
                and bool(((s.get("controller_state") or {}).get("env_state") or {}).get("fault_active", True))
                for s in active_sims
            )
        else:
            eff_reverted = controller_reverted
        raw_hb = store.get_worker_heartbeat_age_s()
        hb_age = round(raw_hb, 1) if raw_hb is not None else None
        alerts = evaluate_three_alerts(
            burn_1h=eff_burn_1h,
            burn_5m=eff_burn_5m,
            burn_threshold=14.4,
            worker_heartbeat_age_s=hb_age,
            worker_stall_threshold_s=60.0,
            controller_reverted=eff_reverted,
            now_iso=utc_now_iso(),
        )
        items = [{"id": a.id, "name": a.name, "severity": a.severity, "state": a.state, "condition": a.condition, "recovery_condition": a.recovery_condition, "window": a.window, "evidence_id": a.evidence_id, "fired_at": a.fired_at} for a in alerts]
        pag = PaginationMeta(page=1, page_size=len(items) or 1, total_items=len(items), total_pages=1, has_next=False, has_previous=False)
        return _ok(request, items, pagination=pag)

    @v1.get("/events", tags=["Platform"], summary="SSE stream backed by DB outbox (supports Last-Event-ID)")
    def stream_events(last_event_id: str | None = Header(default=None, alias="Last-Event-ID")) -> StreamingResponse:
        events = store.list_outbox_events(last_event_id=last_event_id, limit=50)
        return StreamingResponse((format_sse_event(ev) for ev in events), media_type="text/event-stream")

    @v1.post("/controls/kill-switch", tags=["Platform"], response_model=ApiResponse[dict[str, Any]], summary="Engage or release global kill switch")
    def set_kill_switch(body: KillSwitchRequest, request: Request = None) -> dict[str, Any]:  # type: ignore[assignment]
        store.set_kill_switch(body.engaged, actor=body.actor)
        return _ok(request, _platform_status_dto(store, app))

    @v1.post("/controls/autonomy", tags=["Platform"], response_model=ApiResponse[dict[str, Any]], summary="Set autonomy level L0-L3")
    def set_autonomy(body: AutonomyRequest, request: Request = None) -> dict[str, Any]:  # type: ignore[assignment]
        target_level = body.autonomy or body.level
        if target_level is None:
            raise AppApiError(ErrorCode.VALIDATION_ERROR, "Must supply 'autonomy' or 'level'.")
        settings = store.get_platform_settings()
        if settings["kill_switch_engaged"] and target_level != AutonomyLevel.L0:
            raise AppApiError(ErrorCode.KILL_SWITCH_ACTIVE, "Cannot raise autonomy while kill switch is engaged.")
        store.set_autonomy(target_level, actor=body.actor)
        return _ok(request, _platform_status_dto(store, app))

    @v1.get("/agent/runs", tags=["Platform"], response_model=ApiResponse[list[dict[str, Any]]], summary="List bounded agent runs")
    def list_agent_runs(
        incident_id: str | None = None,
        limit: int = Query(default=50, ge=1, le=100),
        request: Request = None,  # type: ignore[assignment]
    ) -> dict[str, Any]:
        eff_limit = limit if isinstance(limit, int) else 50
        items = store.list_agent_runs(incident_id=incident_id, limit=eff_limit)
        pag = PaginationMeta(page=1, page_size=eff_limit, total_items=len(items), total_pages=1, has_next=False, has_previous=False)
        return _ok(request, items, pagination=pag)

    @v1.get("/agent/runs/{agent_run_id}", tags=["Platform"], response_model=ApiResponse[dict[str, Any]], summary="Get agent run trajectory")
    def get_agent_run_detail(agent_run_id: str, request: Request = None) -> dict[str, Any]:  # type: ignore[assignment]
        run = store.get_agent_run(agent_run_id)
        if run is None:
            raise AppApiError(ErrorCode.RESOURCE_NOT_FOUND, f"Unknown agent run: {agent_run_id}")
        return _ok(request, {**run, "steps": store.list_agent_steps(agent_run_id)})

    @v1.post("/agent/runs/{agent_run_id}/takeover", tags=["Platform"], response_model=ApiResponse[dict[str, Any]], summary="Human operator takeover of agent run")
    def takeover_agent_run(agent_run_id: str, actor: str = "sre-operator", request: Request = None) -> dict[str, Any]:  # type: ignore[assignment]
        run = store.get_agent_run(agent_run_id)
        if run is None:
            raise AppApiError(ErrorCode.RESOURCE_NOT_FOUND, f"Unknown agent run: {agent_run_id}")
        run["status"] = "taken_over"
        run["termination_reason"] = f"Human operator ({actor}) took over execution."
        run["finished_at"] = datetime.now(UTC)
        store.save_agent_run(run)
        store.append_history(HistoryEvent(f"EVT-{uuid.uuid4().hex[:8]}", run["incident_id"], "human_takeover", actor, datetime.now(UTC), f"Took over agent run {agent_run_id}."))
        return _ok(request, run)

    def _run_agent_for_incident(inc: Incident, adapter: str) -> dict[str, Any]:
        settings = store.get_platform_settings()
        sim = store.get_simulation_run_for_incident(inc.id)
        budget, wall_s, max_tok = _load_agent_budget()
        agent_run_id = f"AG-{uuid.uuid4().hex[:8]}"

        if adapter == "fault":
            raw_outputs = FaultReplayReasoningAdapter().raw_outputs()
            res = run_bounded_agent(
                raw_outputs=raw_outputs,
                untrusted_texts=[],
                known_evidence_ids={"MET-A4", "LOG-A1", "SPN-A3", "CFG-014"},
                autonomy_level=settings["autonomy"],
                kill_switch_engaged=settings["kill_switch_engaged"],
                budget=budget,
                halt_on_proposal=False,
            )
            store.save_agent_run(
                {
                    "id": agent_run_id,
                    "run_id": sim["id"] if sim else None,
                    "incident_id": inc.id,
                    "adapter": "fault",
                    "status": res.status,
                    "steps_used": len(res.trajectory),
                    "max_steps": budget.max_steps,
                    "tool_calls_used": len(res.trajectory),
                    "max_tool_calls": budget.max_tool_calls,
                    "tokens_used": 0,
                    "max_tokens": max_tok,
                    "termination_reason": res.termination_reason,
                    "injection_flags": res.injection_flags,
                    "finished_at": datetime.now(UTC),
                }
            )
            for s in res.trajectory:
                store.save_agent_step(
                    {
                        "id": f"STEP-{uuid.uuid4().hex[:8]}",
                        "agent_run_id": agent_run_id,
                        "step_number": s.step_number,
                        "tool": s.tool,
                        "arguments": s.arguments,
                        "result": s.result,
                        "guardrail_decisions": [{"layer": g.layer, "passed": g.passed, "reason": g.reason} for g in s.guardrail_decisions],
                        "reasoning_summary": s.reasoning_summary,
                    }
                )
            return {
                "id": agent_run_id,
                "incident_id": inc.id,
                "adapter": "fault",
                "status": res.status,
                "autonomy_level": res.autonomy_level.value,
                "kill_switch_engaged": res.kill_switch_engaged,
                "injection_flags": res.injection_flags,
                "termination_reason": res.termination_reason,
                "steps": store.list_agent_steps(agent_run_id),
            }

        dispatcher = ToolDispatcher(
            store=store,
            incident_id=inc.id,
            run_id=sim["id"] if sim else None,
            sim_clock_utc=sim["sim_clock_utc"] if sim else None,
            phase=sim["phase"] if sim else "pre_action",
            rag_index=rag_index,
        )
        with trace_stage("agent.run", {"incident_id": inc.id, "adapter": adapter}):
            if adapter == "llm":
                out = GeminiReasoningAdapter(client=app.state.gemini_client).investigate(
                    dispatcher,
                    initial_summary=inc.summary,
                    autonomy_level=settings["autonomy"],
                    kill_switch_engaged=settings["kill_switch_engaged"],
                    budget=budget,
                    wall_time_seconds=wall_s,
                    max_tokens=max_tok,
                )
            else:
                out = DeterministicRulesReasoningAdapter().investigate(
                    dispatcher,
                    initial_summary=inc.summary,
                    autonomy_level=settings["autonomy"],
                    kill_switch_engaged=settings["kill_switch_engaged"],
                    budget=budget,
                )

        steps_data = out.get("steps", [])
        store.save_agent_run(
            {
                "id": agent_run_id,
                "run_id": sim["id"] if sim else None,
                "incident_id": inc.id,
                "adapter": out.get("adapter", adapter),
                "status": out["status"],
                "steps_used": len(steps_data),
                "max_steps": budget.max_steps,
                "tool_calls_used": len(steps_data),
                "max_tool_calls": budget.max_tool_calls,
                "tokens_used": out.get("tokens_used", 0),
                "max_tokens": max_tok,
                "termination_reason": out.get("termination_reason", ""),
                "injection_flags": out.get("injection_flags", []),
                "finished_at": datetime.now(UTC),
            }
        )
        for st in steps_data:
            store.save_agent_step(
                {
                    "id": st.get("id", f"STEP-{uuid.uuid4().hex[:8]}"),
                    "agent_run_id": agent_run_id,
                    "step_number": st["step"],
                    "tool": st["tool"],
                    "arguments": st.get("arguments", {}),
                    "result": st.get("result", ""),
                    "evidence_ids": st.get("evidence_ids", []),
                    "rag_chunk_ids": st.get("rag_chunk_ids", []),
                    "guardrail_decisions": st.get("guardrails", []),
                    "reasoning_summary": st.get("reasoning_summary", ""),
                    "tokens": st.get("tokens", 0),
                }
            )
        if out.get("injection_flags"):
            store.append_history(
                HistoryEvent(f"EVT-{uuid.uuid4().hex[:8]}", inc.id, "injection_flagged", "input-guardrail", datetime.now(UTC), f"Flagged untrusted instructions: {out['injection_flags']}")
            )
        proposal = out.get("proposal")
        if proposal and proposal.get("disposition") == "propose" and inc.status in {IncidentStatus.DETECTED, IncidentStatus.ATTRIBUTING}:
            inc.attributed_cause = proposal
            if inc.status == IncidentStatus.DETECTED:
                transition_incident(inc, IncidentStatus.ATTRIBUTING)
            transition_incident(inc, IncidentStatus.ATTRIBUTED)
            store.save_incident(inc)
            store.append_history(
                HistoryEvent(f"EVT-{uuid.uuid4().hex[:8]}", inc.id, "cause_attributed", out.get("adapter", adapter), datetime.now(UTC), str(proposal.get("summary", "Agent proposed attribution.")))
            )
        return {
            "id": agent_run_id,
            "incident_id": inc.id,
            "adapter": out.get("adapter", adapter),
            "fallback_reason": out.get("fallback_reason"),
            "status": out["status"],
            "autonomy_level": out["autonomy_level"],
            "kill_switch_engaged": out["kill_switch_engaged"],
            "injection_flags": out.get("injection_flags", []),
            "rag_chunks": out.get("rag_chunks", []),
            "proposal": proposal,
            "termination_reason": out.get("termination_reason", ""),
            "steps": store.list_agent_steps(agent_run_id),
        }

    @v1.post("/agent/runs", tags=["Platform"], response_model=ApiResponse[dict[str, Any]], summary="Run bounded agent with guardrails and trajectory")
    def start_agent_run(body: AgentRunRequest, request: Request = None) -> dict[str, Any]:  # type: ignore[assignment]
        inc = store.get_incident(body.incident_id)
        if inc is None:
            raise AppApiError(ErrorCode.INCIDENT_NOT_FOUND, f"Unknown incident: {body.incident_id}")
        return _ok(request, _run_agent_for_incident(inc, body.adapter))

    @v1.get("/scenarios", tags=["Scenarios"], response_model=ApiResponse[list[dict[str, Any]]], summary="List simulation scenarios A-R")
    def list_scenarios(request: Request = None) -> dict[str, Any]:  # type: ignore[assignment]
        pag = PaginationMeta(page=1, page_size=len(SCENARIO_CATALOG), total_items=len(SCENARIO_CATALOG), total_pages=1, has_next=False, has_previous=False)
        return _ok(request, SCENARIO_CATALOG, pagination=pag)

    @v1.post("/scenarios/{scenario_id}/runs", tags=["Scenarios"], response_model=ApiResponse[dict[str, Any]], summary="Start isolated simulation run")
    def launch_scenario_run(scenario_id: str, body: ScenarioRunRequest | None = None, request: Request = None) -> dict[str, Any]:  # type: ignore[assignment]
        req_body = body or ScenarioRunRequest()
        sid = scenario_id.upper()
        if req_body.seed_incident_id:
            seed_inc = store.get_incident(req_body.seed_incident_id)
            if seed_inc is None:
                raise AppApiError(ErrorCode.INCIDENT_NOT_FOUND, f"Unknown seed incident: {req_body.seed_incident_id}")
            sid = infer_scenario_from_seed(seed_inc, scenario_override=scenario_id if scenario_id.upper() in {s["id"] for s in SCENARIO_CATALOG} else None)
        try:
            sim_res = start_simulation_run(store, scenario_id=sid, seed_incident_id=req_body.seed_incident_id)
        except FileNotFoundError as exc:
            raise AppApiError(ErrorCode.RESOURCE_NOT_FOUND, str(exc)) from exc
        inc = store.get_incident(sim_res["incident_id"])
        agent_res = _run_agent_for_incident(inc, req_body.adapter) if (inc and req_body.auto_investigate) else None
        refreshed = store.get_incident(sim_res["incident_id"]) if inc else None
        return _ok(
            request,
            {
                "simulation_run": {
                    "id": sim_res["simulation_run"]["id"],
                    "seed_incident_id": sim_res["simulation_run"]["seed_incident_id"],
                    "incident_id": sim_res["incident_id"],
                    "phase": sim_res["simulation_run"]["phase"],
                    "sim_clock_utc": sim_res["simulation_run"]["sim_clock_utc"].strftime("%Y-%m-%dT%H:%M:%SZ"),
                },
                "incident": _incident_detail_dto(refreshed, store) if refreshed else None,
                "agent_run": agent_res,
            },
        )

    @v1.get(
        "/runs/{run_id}",
        tags=["Scenarios"],
        response_model=ApiResponse[dict[str, Any]],
        responses={404: {"model": ApiErrorResponse}},
        summary="Get simulation run state",
    )
    def get_simulation_run(run_id: str, request: Request = None) -> dict[str, Any]:  # type: ignore[assignment]
        sim = store.get_simulation_run(run_id)
        if sim is None:
            raise AppApiError(ErrorCode.RESOURCE_NOT_FOUND, f"Unknown simulation run: {run_id}", [{"run_id": run_id}])
        return _ok(request, {**sim, "sim_clock_utc": sim["sim_clock_utc"].strftime("%Y-%m-%dT%H:%M:%SZ")})

    @v1.post(
        "/runs/{run_id}/faults",
        tags=["Scenarios"],
        response_model=ApiResponse[dict[str, Any]],
        responses={404: {"model": ApiErrorResponse}},
        summary="Inject or toggle a fault in a simulation run",
    )
    def inject_run_fault(
        run_id: str,
        body: RunFaultRequest,
        request: Request = None,  # type: ignore[assignment]
    ) -> dict[str, Any]:
        updated = store.update_simulation_faults(
            run_id,
            fault_type=body.fault_type,
            enabled=body.enabled,
            details=body.details,
        )
        if updated is None:
            raise AppApiError(ErrorCode.RESOURCE_NOT_FOUND, f"Unknown simulation run: {run_id}", [{"run_id": run_id}])
        store.append_history(
            HistoryEvent(
                f"EVT-{uuid.uuid4().hex[:8]}",
                updated["incident_id"],
                "simulation_fault_injected",
                body.actor,
                datetime.now(UTC),
                f"Simulation fault {body.fault_type}={'enabled' if body.enabled else 'disabled'} on {run_id}.",
            )
        )
        return _ok(request, {**updated, "sim_clock_utc": updated["sim_clock_utc"].strftime("%Y-%m-%dT%H:%M:%SZ")})

    @v1.get("/autonomous/status", tags=["Platform"], response_model=ApiResponse[dict[str, Any]], summary="Get autonomous simulator & incident commander status")
    def get_autonomous_status(request: Request = None) -> dict[str, Any]:  # type: ignore[assignment]
        cfg = store.get_autonomous_config()
        monitoring = store.list_simulations_by_status(["MONITORING"], limit=20)
        active = store.list_simulations_by_status(["ACTIVE"], limit=20)
        return _ok(
            request,
            {
                "enabled": cfg["enabled"],
                "mode": cfg["mode"],
                "interval_seconds": cfg["interval_seconds"],
                "sequential_cursor": cfg["sequential_cursor"],
                "logical_clock_utc": cfg["logical_clock_iso"],
                "last_fault_at": cfg["last_fault_at_iso"],
                "cycle_count": cfg["cycle_count"],
                "last_summary": cfg["last_summary"],
                "pending_monitoring_runs": len(monitoring),
                "active_simulation_runs": len(active),
                "worker_thread_alive": bool(orchestrator._thread and orchestrator._thread.is_alive()),
                "smtp": SmtpEmailService().status(),
            },
        )

    @v1.get("/controls/smtp", tags=["Platform"], response_model=ApiResponse[dict[str, Any]], summary="Get SMTP email notification configuration status")
    def get_smtp_status(request: Request = None) -> dict[str, Any]:  # type: ignore[assignment]
        return _ok(request, SmtpEmailService().status())

    @v1.post("/controls/smtp/test", tags=["Platform"], response_model=ApiResponse[dict[str, Any]], summary="Send a test SMTP incident notification email")
    def send_test_smtp(request: Request = None) -> dict[str, Any]:  # type: ignore[assignment]
        res = SmtpEmailService().send_incident_notification(
            "smtp.test",
            {"incident_id": "SMTP-CHECK", "severity": "INFO", "summary": "Test SMTP notification from CHA-BAGAN OPS AI backend."},
        )
        return _ok(request, res)

    @v1.post("/autonomous/config", tags=["Platform"], response_model=ApiResponse[dict[str, Any]], summary="Configure autonomous simulator & commander")
    def update_autonomous_config(body: AutonomousConfigRequest, request: Request = None) -> dict[str, Any]:  # type: ignore[assignment]
        updated = store.update_autonomous_config(
            enabled=body.enabled,
            mode=body.mode,
            interval_seconds=body.interval_seconds,
        )
        return _ok(
            request,
            {
                "enabled": updated["enabled"],
                "mode": updated["mode"],
                "interval_seconds": updated["interval_seconds"],
                "sequential_cursor": updated["sequential_cursor"],
                "logical_clock_utc": updated["logical_clock_iso"],
                "last_fault_at": updated["last_fault_at_iso"],
                "cycle_count": updated["cycle_count"],
                "last_summary": updated["last_summary"],
            },
        )

    @v1.get("/autonomous/feed", tags=["Platform"], response_model=ApiResponse[list[dict[str, Any]]], summary="List recent autonomous incidents, AI actions, and approvals")
    def get_autonomous_feed(
        limit: int = Query(default=10, ge=1, le=50),
        request: Request = None,  # type: ignore[assignment]
    ) -> dict[str, Any]:
        eff_limit = limit if isinstance(limit, int) else 10
        items = store.get_autonomous_feed(limit=eff_limit)
        pag = PaginationMeta(page=1, page_size=eff_limit, total_items=len(items), total_pages=1, has_next=False, has_previous=False)
        return _ok(request, items, pagination=pag)

    @v1.post("/autonomous/tick", tags=["Platform"], response_model=ApiResponse[dict[str, Any]], summary="Execute one deterministic autonomous simulator + monitor + commander cycle")
    def trigger_autonomous_tick(body: AutonomousTickRequest | None = None, request: Request = None) -> dict[str, Any]:  # type: ignore[assignment]
        req_b = body or AutonomousTickRequest()
        if req_b.scenario_id and req_b.scenario_id.upper() != "CREATIVE" and req_b.scenario_id.upper() not in {s["id"] for s in SCENARIO_CATALOG}:
            raise AppApiError(ErrorCode.RESOURCE_NOT_FOUND, f"Unknown scenario '{req_b.scenario_id}'.")
        res = orchestrator.run_once(
            emit_baseline=req_b.emit_baseline,
            force_inject=req_b.force_inject,
            scenario_id=req_b.scenario_id,
        )
        return _ok(request, res)

    @v1.post(
        "/repos/scan",
        tags=["Platform"],
        response_model=ApiResponse[dict[str, Any]],
        responses={404: {"model": ApiErrorResponse}, 422: {"model": ApiErrorResponse}},
        summary="Clone/copy a custom local or Git repository into an isolated sandbox, scan configs/lint/pytest, and run L0-L3 remediation",
    )
    def scan_custom_repository(body: RepoScanRequest | None = None, request: Request = None) -> dict[str, Any]:  # type: ignore[assignment]
        req_b = body or RepoScanRequest()
        source = (req_b.repo_path_or_url or "").strip() or (default_custom_repo_source() or "")
        if not source:
            raise AppApiError(
                ErrorCode.VALIDATION_ERROR,
                "Provide repo_path_or_url in request body or set TARGET_REPO_PATH in backend/.env.",
            )
        if req_b.autonomy is not None:
            store.set_autonomy(req_b.autonomy, actor="repo-scan-api")
        try:
            scanned = scan_custom_repo_blueprint(store, source=source, branch=req_b.branch)
        except FileNotFoundError as exc:
            raise AppApiError(ErrorCode.RESOURCE_NOT_FOUND, str(exc), [{"source": source}]) from exc
        except ValueError as exc:
            raise AppApiError(ErrorCode.VALIDATION_ERROR, str(exc), [{"source": source}]) from exc

        cycle_res = None
        incident_dto = None
        detected_ids: list[str] = []
        if req_b.run_autonomous_cycle and not scanned["healthy"]:
            cycle_res = orchestrator.run_once(emit_baseline=False, force_inject=False, skip_simulator=True)
            detected_ids = list(cycle_res.get("detected_incidents") or [])
            if detected_ids:
                bundle = store.get_incident_bundle(detected_ids[0])
                if bundle:
                    incident_dto = _incident_detail_dto(bundle["incident"], store, bundle=bundle)

        return _ok(
            request,
            {
                "run_id": scanned["run_id"],
                "source": source,
                "healthy": scanned["healthy"],
                "repo": scanned["repo"],
                "scan": scanned["scan"],
                "cycle": cycle_res,
                "detected_incidents": detected_ids,
                "incident": incident_dto,
            },
        )

    app.include_router(v1)
    return app


app = create_app()
