from __future__ import annotations

import os
from types import SimpleNamespace

import pytest
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import event

from cha_bagan.adapters.api import (
    ActionRequest,
    ApprovalRequest,
    AutonomyRequest,
    ClosureRequest,
    KillSwitchRequest,
    PlanRequest,
    RunFaultRequest,
    ScenarioRunRequest,
    SloPatchRequest,
    VerificationRequest,
    create_app,
)
from cha_bagan.adapters.api_schemas import AppApiError, ErrorCode
from cha_bagan.adapters.db import SqlAlchemyAuditStore
from cha_bagan.adapters.live_telemetry import LiveTelemetryAdapter
from cha_bagan.adapters.rag import HybridKnowledgeIndex
from cha_bagan.adapters.reasoning import GeminiReasoningAdapter
from cha_bagan.adapters.seed import seed_demo_incidents
from cha_bagan.adapters.simulation import start_simulation_run
from cha_bagan.adapters.tool_dispatcher import ToolDispatcher
from cha_bagan.domain.models import AutonomyLevel, IncidentStatus


def _iter_routes(routes):
    for r in routes:
        if hasattr(r, "original_router"):
            yield from _iter_routes(r.original_router.routes)
        elif hasattr(r, "routes"):
            yield from _iter_routes(r.routes)
        else:
            yield getattr(r, "path", None) or "", r


def _route(app, path: str, method: str = "GET"):
    for full_path, r in _iter_routes(app.routes):
        if full_path == path and method in getattr(r, "methods", set()):
            return r.endpoint
    raise AssertionError(f"Route {method} {path} not found")


def test_hybrid_rag_retrieval_provenance_and_no_answer_leakage() -> None:
    idx = HybridKnowledgeIndex()
    assert len(idx.chunks) >= 4
    # Zero scenario IDs or ground-truth leaked labels in corpus
    for ch in idx.chunks:
        assert "INC-001" not in ch.text
        assert "Scenario A" not in ch.text

    res_uo = idx.search_knowledge("upstream_rq_pending_overflow 503 UO DestinationRule", top_k=3)
    assert len(res_uo) >= 1
    assert res_uo[0]["untrusted_data"] is True
    assert res_uo[0]["chunk_id"].startswith("KB-")
    assert "UO" in res_uo[0]["text"] or "DestinationRule" in res_uo[0]["text"]

    # Exact identifier discipline: fx-rates-service vs fx-rates-cache
    res_fx = idx.search_knowledge("fx-rates-service topology edge", top_k=2)
    assert any("fx-rates-service" in c["text"] for c in res_fx)


def test_simulation_run_isolation_and_zero_leakage_across_seeded_cases() -> None:
    store = SqlAlchemyAuditStore("sqlite:///:memory:", create_schema=True)
    seed_demo_incidents(store, per_scenario=1)  # 9 distinct demo scenario cases
    demos = [inc for inc in store.list_incidents() if inc.id.startswith("INC-DEMO-")]
    assert len(demos) == 9

    for seed_inc in demos:
        before_cause = dict(seed_inc.attributed_cause or {})
        sc = str(before_cause["scenario_id"])
        sim = start_simulation_run(store, scenario_id=sc, seed_incident_id=seed_inc.id)
        run_inc = store.get_incident(sim["incident_id"])
        assert run_inc is not None
        # Seed stays completely immutable; newly created simulation run leaks zero diagnosis!
        assert run_inc.status == IncidentStatus.DETECTED
        assert run_inc.attributed_cause is None
        assert store.get_incident(seed_inc.id).attributed_cause == before_cause  # type: ignore[union-attr]

        # Future post-action telemetry MUST remain hidden during pre_action clock
        dispatcher = ToolDispatcher(
            store=store,
            incident_id=run_inc.id,
            run_id=sim["simulation_run"]["id"],
            sim_clock_utc=sim["simulation_run"]["sim_clock_utc"],
            phase="pre_action",
        )
        metrics = dispatcher.dispatch("query_metrics", {"limit": 50})["items"]
        assert not any(m["evidence_id"] == "POST-MET-001" for m in metrics)


def test_native_gemini_manual_function_calling_loop_with_fake_client() -> None:
    store = SqlAlchemyAuditStore("sqlite:///:memory:", create_schema=True)
    sim = start_simulation_run(store, scenario_id="A", seed_incident_id="SEED-A")
    inc_id = sim["incident_id"]
    seen_configs = []

    class FakeModels:
        def __init__(self) -> None:
            self.turn = 0

        def generate_content(self, *, model: str, contents, config):
            self.turn += 1
            seen_configs.append(config)
            if self.turn == 1:
                return SimpleNamespace(
                    candidates=[SimpleNamespace(content=SimpleNamespace(role="model", parts=[]))],
                    function_calls=[
                        SimpleNamespace(id="call-1", name="query_metrics", args={"limit": 10}),
                        SimpleNamespace(id="call-2", name="list_changes", args={"limit": 10}),
                        SimpleNamespace(id="call-3", name="search_knowledge", args={"query": "UO DestinationRule", "top_k": 2}),
                    ],
                    usage_metadata=SimpleNamespace(total_token_count=120),
                )
            # Second turn: propose using ONLY real evidence IDs observed in turn 1 tool outputs
            return SimpleNamespace(
                candidates=[SimpleNamespace(content=SimpleNamespace(role="model", parts=[]))],
                function_calls=[
                    SimpleNamespace(
                        id="call-4",
                        name="propose_attribution",
                        args={
                            "disposition": "propose",
                            "symptom_service": "payments-api",
                            "object_kind": "DestinationRule",
                            "object_name": "ledger-service",
                            "field": "trafficPolicy.connectionPool.tcp.maxConnections",
                            "previous_value": "200",
                            "current_value": "20",
                            "change_id": "a41f9c2",
                            "mechanism": "UO",
                            "support_ids": ["MET-A1", "a41f9c2"],
                            "summary": "Matched UO overflow to DestinationRule pool commit.",
                        },
                    )
                ],
                usage_metadata=SimpleNamespace(total_token_count=90),
            )

    fake_client = SimpleNamespace(models=FakeModels())
    adapter = GeminiReasoningAdapter(api_key="fake-test-key", model="gemini-2.5-flash", client=fake_client)
    dispatcher = ToolDispatcher(
        store=store,
        incident_id=inc_id,
        run_id=sim["simulation_run"]["id"],
        sim_clock_utc=sim["simulation_run"]["sim_clock_utc"],
        phase="pre_action",
    )
    out = adapter.investigate(
        dispatcher,
        initial_summary="Edge 503 anomaly",
        autonomy_level=AutonomyLevel.L1,
        kill_switch_engaged=False,
    )

    assert out["adapter"] == "gemini"
    assert out["status"] == "awaiting_approval"
    assert len(out["steps"]) == 4
    assert [s["tool"] for s in out["steps"]] == ["query_metrics", "list_changes", "search_knowledge", "propose_attribution"]
    assert len(out["rag_chunks"]) >= 1
    # Verify automatic function calling was explicitly disabled
    assert seen_configs[0].automatic_function_calling.disable is True


def test_vertical_slice_db_controls_no_client_shortcuts_and_standardized_envelope(tmp_path) -> None:
    db_url = f"sqlite:///{(tmp_path / 'shared_replicas.db').as_posix()}"
    app1 = create_app(db_url, seed=False)
    app2 = create_app(db_url, seed=False)

    # CORS middleware configured
    assert any(m.cls is CORSMiddleware for m in app1.user_middleware)

    # Launch isolated Scenario A run & run rules investigation on app1
    started = _route(app1, "/api/v1/scenarios/{scenario_id}/runs", "POST")(
        "A", ScenarioRunRequest(adapter="rules", auto_investigate=True)
    )
    assert started["success"] is True
    inc_id = started["data"]["incident"]["id"]
    assert started["data"]["incident"]["status"] == "ATTRIBUTED"
    assert started["data"]["agent_run"]["adapter"] == "rules"

    # Standardized envelope verified across list/resource routes
    for ep, kwargs in (
        ("/api/v1/services", {}),
        ("/api/v1/slo", {}),
        ("/api/v1/topology", {}),
        ("/api/v1/scenarios", {}),
        ("/api/v1/approvals", {}),
    ):
        res = _route(app1, ep)(**kwargs)
        assert res["success"] is True and res["error"] is None and res["meta"]["api_version"] == "v1"

    runs = _route(app1, "/api/v1/agent/runs")(incident_id=inc_id, limit=10)
    assert runs["success"] is True and len(runs["data"]) >= 1
    hist = _route(app1, "/api/v1/history/{entity_id}")("all", limit=20)
    assert hist["success"] is True and len(hist["data"]) >= 1

    # Executing WITHOUT persisted approved plan fails cleanly (NO body.approved bypass)
    with pytest.raises(AppApiError) as no_apr:
        _route(app1, "/api/v1/incidents/{incident_id}/actions", "POST")(
            inc_id,
            ActionRequest(action="roll_back", target="DestinationRule/ledger-service", idempotency_key="k-p5-1"),
        )
    assert no_apr.value.code == ErrorCode.APPROVAL_REQUIRED

    # Plan -> Approve -> Execute -> Digest Conflict -> Replay
    plan_res = _route(app1, "/api/v1/incidents/{incident_id}/plans", "POST")(
        inc_id, PlanRequest(target="DestinationRule/ledger-service", actor="planner")
    )
    plan_id = plan_res["data"]["plan_id"]
    _route(app1, "/api/v1/incidents/{incident_id}/approvals", "POST")(
        inc_id, ApprovalRequest(approval_id=plan_id, decision="approved", actor="sre-lead")
    )

    # Kill switch engaged on app1 immediately blocks execution on replica app2!
    _route(app1, "/api/v1/controls/kill-switch", "POST")(KillSwitchRequest(engaged=True))
    assert _route(app2, "/api/v1/platform/status")()["data"]["autonomy"] == "L0"
    with pytest.raises(AppApiError) as ks_err:
        _route(app2, "/api/v1/incidents/{incident_id}/actions", "POST")(
            inc_id,
            ActionRequest(action="roll_back", target="DestinationRule/ledger-service", idempotency_key="k-p5-1", plan_id=plan_id),
        )
    assert ks_err.value.code == ErrorCode.KILL_SWITCH_ACTIVE

    # Disengage kill switch & restore L2 -> execute on app2 -> digest conflict on app1 -> replay on app1
    _route(app1, "/api/v1/controls/kill-switch", "POST")(KillSwitchRequest(engaged=False))
    _route(app1, "/api/v1/controls/autonomy", "POST")(AutonomyRequest(autonomy=AutonomyLevel.L2))
    exec_res = _route(app2, "/api/v1/incidents/{incident_id}/actions", "POST")(
        inc_id,
        ActionRequest(action="roll_back", target="DestinationRule/ledger-service", idempotency_key="k-p5-1", plan_id=plan_id),
    )
    assert exec_res["data"]["status"] == "executed"

    with pytest.raises(AppApiError) as diff_err:
        _route(app1, "/api/v1/incidents/{incident_id}/actions", "POST")(
            inc_id,
            ActionRequest(action="quarantine", target="DestinationRule/ledger-service", idempotency_key="k-p5-1"),
        )
    assert diff_err.value.code == ErrorCode.IDEMPOTENCY_CONFLICT

    replay = _route(app1, "/api/v1/incidents/{incident_id}/actions", "POST")(
        inc_id,
        ActionRequest(action="roll_back", target="DestinationRule/ledger-service", idempotency_key="k-p5-1"),
    )
    assert replay["data"]["replayed"] is True

    # Independent verification reads post-action observations and allows human closure
    ver = _route(app1, "/api/v1/incidents/{incident_id}/verification", "POST")(
        inc_id, VerificationRequest(hold_seconds=300)
    )
    assert ver["data"]["recovered"] is True
    closed = _route(app1, "/api/v1/incidents/{incident_id}/closure", "POST")(
        inc_id, ClosureRequest(budget_consumed=0.014)
    )
    assert closed["data"]["status"] == "RESOLVED"


def test_hot_endpoints_avoid_n_plus_one_queries(tmp_path) -> None:
    db_url = f"sqlite:///{tmp_path / 'perf.db'}"
    store = SqlAlchemyAuditStore(db_url)
    seed_demo_incidents(store, per_scenario=5)
    app = create_app(db_url, seed=False)
    # Grab the internal store engine used by the app's route closures via /health/ready or reuse db_url;
    # better: bind SQLite listener directly to store.engine when testing store + inspect app's store routes.
    # Re-create store and check app routes via counting SQL statements on all engines created isn't needed if we extract engine:
    list_fn = _route(app, "/api/v1/incidents")
    detail_fn = _route(app, "/api/v1/incidents/{incident_id}")
    status_fn = _route(app, "/api/v1/platform/status")
    history_fn = _route(app, "/api/v1/history/{entity_id}")
    metrics_fn = _route(app, "/metrics")

    # Warm settings row once (startup lifespan creates/fetches 'global')
    status_fn()

    # Locate the store bound to list_fn closure to instrument its exact SQLAlchemy engine
    app_store = next(
        cell.cell_contents
        for cell in (list_fn.__closure__ or ())
        if isinstance(cell.cell_contents, SqlAlchemyAuditStore)
    )
    queries: list[str] = []

    def _count_sql(*_args: object) -> None:
        queries.append("sql")

    event.listen(app_store.engine, "before_cursor_execute", _count_sql)
    try:
        queries.clear()
        page_res = list_fn(page=1, page_size=20)
        assert len(queries) == 1, f"list_incidents executed {len(queries)} queries (expected 1)"
        assert len(page_res["data"]) == 20
        assert page_res["meta"]["pagination"]["total_items"] == 45

        queries.clear()
        sev_res = list_fn(severity="SEV-1", page=1, page_size=10)
        assert len(queries) == 1
        assert all(it["severity"] == "SEV-1" for it in sev_res["data"])

        queries.clear()
        svc_res = list_fn(service="gateway-edge", page=1, page_size=10)
        assert len(queries) == 1
        assert len(svc_res["data"]) > 0
        assert all(it["primary_service"] == "gateway-edge" for it in svc_res["data"])

        queries.clear()
        det = detail_fn("INC-DEMO-0001")
        assert len(queries) <= 2, f"get_incident executed {len(queries)} queries (expected <=2)"
        assert det["data"]["id"] == "INC-DEMO-0001"

        queries.clear()
        st_res = status_fn()
        assert len(queries) == 1, f"platform/status executed {len(queries)} queries (expected 1)"
        assert st_res["success"] is True

        queries.clear()
        hist_res = history_fn("all", limit=10)
        assert len(queries) == 1, f"history/all executed {len(queries)} queries (expected 1)"
        assert len(hist_res["data"]) == 10
        assert hist_res["meta"]["pagination"]["has_next"] is True

        queries.clear()
        met_res = metrics_fn()
        assert len(queries) == 1, f"/metrics executed {len(queries)} queries (expected 1)"
        assert b"cha_bagan_incidents_total 45" in met_res.body
    finally:
        event.remove(app_store.engine, "before_cursor_execute", _count_sql)


def test_contract_runs_faults_slo_patch_and_persisted_verification(tmp_path) -> None:
    db_url = f"sqlite:///{tmp_path / 'contract_ext.db'}"
    app = create_app(db_url, seed=False)
    started = _route(app, "/api/v1/scenarios/{scenario_id}/runs", "POST")(
        "A", ScenarioRunRequest(adapter="rules", auto_investigate=True)
    )
    run_id = started["data"]["simulation_run"]["id"]
    inc_id = started["data"]["simulation_run"]["incident_id"]

    # GET /api/v1/runs/{run_id} & POST /api/v1/runs/{run_id}/faults
    run_info = _route(app, "/api/v1/runs/{run_id}")(run_id)
    assert run_info["success"] is True
    assert run_info["data"]["id"] == run_id

    fault_res = _route(app, "/api/v1/runs/{run_id}/faults", "POST")(
        run_id, RunFaultRequest(fault_type="self_heal_conflict", enabled=True, details={"owner": "argocd"})
    )
    assert fault_res["data"]["controller_state"]["self_heal_active"] is True
    assert fault_res["data"]["controller_state"]["faults"]["self_heal_conflict"]["enabled"] is True
    # Clear self-heal fault so remediation plan can proceed to verification
    cleared = _route(app, "/api/v1/runs/{run_id}/faults", "POST")(
        run_id, RunFaultRequest(fault_type="self_heal_conflict", enabled=False)
    )
    assert cleared["data"]["controller_state"]["self_heal_active"] is False

    # PATCH /api/v1/slo/{service_id} updates version + dynamic GET /api/v1/slo
    patched = _route(app, "/api/v1/slo/{service_id}", "PATCH")(
        "payments-api", SloPatchRequest(objective=0.995, expected_version=0)
    )
    assert patched["data"]["objective"] == 0.995
    assert patched["data"]["version"] == 1

    with pytest.raises(AppApiError) as conflict:
        _route(app, "/api/v1/slo/{service_id}", "PATCH")(
            "payments-api", SloPatchRequest(objective=0.99, expected_version=0)
        )
    assert conflict.value.code == ErrorCode.INVALID_STATE_TRANSITION

    slos = _route(app, "/api/v1/slo")()
    pay_slo = next(s for s in slos["data"] if s["service_id"] == "payments-api")
    assert pay_slo["objective"] == 0.995
    assert pay_slo["version"] == 1

    # Persisted verification shows up inside GET /api/v1/incidents/{id}
    _route(app, "/api/v1/controls/autonomy", "POST")(AutonomyRequest(autonomy=AutonomyLevel.L2))
    plan_res = _route(app, "/api/v1/incidents/{incident_id}/plans", "POST")(
        inc_id, PlanRequest(target="DestinationRule/ledger-service", actor="planner")
    )
    _route(app, "/api/v1/incidents/{incident_id}/approvals", "POST")(
        inc_id, ApprovalRequest(approval_id=plan_res["data"]["plan_id"], decision="approved", actor="sre-lead")
    )
    _route(app, "/api/v1/incidents/{incident_id}/actions", "POST")(
        inc_id, ActionRequest(action="roll_back", target="DestinationRule/ledger-service", idempotency_key="k-ver-1")
    )
    _route(app, "/api/v1/incidents/{incident_id}/verification", "POST")(
        inc_id, VerificationRequest(hold_seconds=300)
    )
    detail = _route(app, "/api/v1/incidents/{incident_id}")(inc_id)
    assert detail["data"]["verification"] is not None
    assert detail["data"]["verification"]["recovered"] is True


def test_live_telemetry_degraded_without_endpoints() -> None:
    lt = LiveTelemetryAdapter(prometheus_url="", loki_url="", tempo_url="")
    assert lt.query_prometheus_range("up", "0", "1")["status"] == "degraded"
    assert lt.query_loki_range('{service="payments-api"}', "0", "1")["status"] == "degraded"
    assert lt.search_tempo_traces('{resource.service.name="payments-api"}')["status"] == "degraded"


@pytest.mark.skipif(not os.getenv("GEMINI_API_KEY"), reason="GEMINI_API_KEY not configured for live Gemini smoke test")
def test_live_gemini_smoke_optional() -> None:
    app = create_app("sqlite:///:memory:", seed=False)
    started = _route(app, "/api/v1/scenarios/{scenario_id}/runs", "POST")(
        "A", ScenarioRunRequest(adapter="llm", auto_investigate=True)
    )
    assert started["success"] is True
    assert started["data"]["agent_run"]["adapter"] in {"gemini", "rules-fallback"}
