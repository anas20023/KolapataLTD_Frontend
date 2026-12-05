from __future__ import annotations

from types import SimpleNamespace

from cha_bagan.adapters.api import (
    ApprovalRequest,
    AutonomousConfigRequest,
    AutonomousTickRequest,
    AutonomyRequest,
    create_app,
)
from cha_bagan.adapters.autonomous import AutonomousOrchestrator
from cha_bagan.adapters.db import SqlAlchemyAuditStore
from cha_bagan.adapters.seed import seed_demo_incidents
from cha_bagan.adapters.simulation import SUPPORTED_AUTONOMOUS_SCENARIOS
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


def _fake_gemini_client():
    class FakeModels:
        def __init__(self) -> None:
            self.calls = 0

        def generate_content(self, *, model: str, contents, config):
            self.calls += 1
            if self.calls % 2 == 1:
                return SimpleNamespace(
                    candidates=[SimpleNamespace(content=SimpleNamespace(role="model", parts=[]))],
                    function_calls=[
                        SimpleNamespace(id="c1", name="query_metrics", args={"limit": 15}),
                        SimpleNamespace(id="c2", name="query_logs", args={"limit": 15}),
                        SimpleNamespace(id="c3", name="get_failed_spans", args={"limit": 15}),
                        SimpleNamespace(id="c4", name="list_changes", args={"limit": 15}),
                        SimpleNamespace(id="c5", name="get_controller_state", args={}),
                        SimpleNamespace(id="c6", name="search_knowledge", args={"query": "UO overflow DestinationRule", "top_k": 2}),
                    ],
                    usage_metadata=SimpleNamespace(total_token_count=150),
                )
            # Extract genuine evidence_ids from turn-1 FunctionResponse tool outputs
            observed_eids = []
            top_change = {"object_kind": "DestinationRule", "object_name": "ledger-service", "field": "maxConnections", "previous_value": "200", "current_value": "20", "change_id": "a41f9c2"}
            for item in contents:
                for p in getattr(item, "parts", None) or []:
                    fr = getattr(p, "function_response", None)
                    if fr and getattr(fr, "name", "") in {"query_metrics", "list_changes"}:
                        resp_items = (getattr(fr, "response", None) or {}).get("items", [])
                        for it in resp_items:
                            if isinstance(it, dict) and it.get("evidence_id"):
                                observed_eids.append(it["evidence_id"])
                        if getattr(fr, "name", "") == "list_changes" and resp_items:
                            for ch in resp_items:
                                if "maxconnections" in str(ch.get("field", "")).lower() or "pendingrequests" in str(ch.get("field", "")).lower():
                                    top_change = ch
                                    break
                            else:
                                top_change = resp_items[0]
            return SimpleNamespace(
                candidates=[SimpleNamespace(content=SimpleNamespace(role="model", parts=[]))],
                function_calls=[
                    SimpleNamespace(
                        id="c7",
                        name="propose_attribution",
                        args={
                            "disposition": "propose",
                            "symptom_service": "payments-api",
                            "object_kind": str(top_change.get("object_kind", "DestinationRule")),
                            "object_name": str(top_change.get("object_name", "ledger-service")),
                            "field": str(top_change.get("field", "maxConnections")),
                            "previous_value": str(top_change.get("previous_value", "200")),
                            "current_value": str(top_change.get("current_value", "20")),
                            "change_id": str(top_change.get("change_id", "a41f9c2")),
                            "mechanism": "UO",
                            "support_ids": observed_eids[:4],
                            "summary": "Gemini native tool loop correlated UO overflow with pool change.",
                        },
                    )
                ],
                usage_metadata=SimpleNamespace(total_token_count=90),
            )

    return SimpleNamespace(models=FakeModels())


def test_autonomous_end_to_end_pipeline_with_gemini_rag_and_no_leakage(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("CHA_BAGAN_SANDBOX_DIR", str(tmp_path / "sim_repos"))
    monkeypatch.delenv("SMTP_HOST", raising=False)
    db_url = f"sqlite:///{(tmp_path / 'auto_e2e.db').as_posix()}"
    fake_client = _fake_gemini_client()
    app = create_app(db_url, seed=False, gemini_client=fake_client, autonomous=False)
    store: SqlAlchemyAuditStore = app.state.store

    # Set L3 autonomy so authorized reversible remediation runs automatically
    _route(app, "/api/v1/controls/autonomy", "POST")(AutonomyRequest(autonomy=AutonomyLevel.L3, actor="ops-lead"))
    _route(app, "/api/v1/autonomous/config", "POST")(
        AutonomousConfigRequest(enabled=True, mode="sequential", interval_seconds=60.0)
    )

    # Tick 1 (Scenario I): Older pool commit at L3 executes automatically without human intervention,
    # emits post-action telemetry from state transition, and passes independent verification!
    tick_i = _route(app, "/api/v1/autonomous/tick", "POST")(
        AutonomousTickRequest(emit_baseline=True, force_inject=True, scenario_id="I")
    )["data"]

    assert tick_i["simulator"]["baseline_count"] >= 3
    assert tick_i["simulator"]["injected_run_id"].startswith("RUN-I-")
    assert len(tick_i["detected_incidents"]) == 1
    inc_id = tick_i["detected_incidents"][0]
    assert inc_id.startswith("INC-AUTO-")
    assert inc_id in tick_i["commander"]["investigated"]
    assert inc_id in tick_i["commander"]["executed"]
    assert inc_id in tick_i["commander"]["verified"]

    # Verify persistent incident, agent run/steps (Gemini + RAG), Git PR saga, verification & audit history
    detail = _route(app, "/api/v1/incidents/{incident_id}")(inc_id)["data"]
    assert detail["status"] == "VERIFYING"
    assert detail["attribution"]["candidates"]
    assert detail["verification"]["recovered"] is True
    assert detail["actions"] and detail["actions"][0]["action_type"] == "roll_back"

    agent_runs = _route(app, "/api/v1/agent/runs")(incident_id=inc_id, limit=5)["data"]
    assert len(agent_runs) == 1
    assert agent_runs[0]["adapter"] == "gemini"
    agent_detail = _route(app, "/api/v1/agent/runs/{agent_run_id}")(agent_runs[0]["id"])["data"]
    assert any(st["tool"] == "search_knowledge" for st in agent_detail["steps"])

    history = _route(app, "/api/v1/history/{entity_id}")(inc_id, limit=50)["data"]
    evt_types = {h["event_type"] for h in history}
    assert {"incident_detected", "cause_attributed", "plan_proposed", "action_executed", "recovery_verified"} <= evt_types

    # Tick 2: Scenario A has a 10-minute recent human hotfix -> even at L3, deterministic human_recency guard
    # holds execution for human approval (Acceptance #10), while NOT duplicating inc_id!
    tick2 = _route(app, "/api/v1/autonomous/tick", "POST")(
        AutonomousTickRequest(emit_baseline=True, force_inject=True, scenario_id="A")
    )["data"]
    assert inc_id not in tick2["commander"]["investigated"]
    assert inc_id not in tick2["commander"]["executed"]
    assert len(_route(app, "/api/v1/agent/runs")(incident_id=inc_id, limit=5)["data"]) == 1

    inc_a = tick2["detected_incidents"][0]
    assert _route(app, "/api/v1/incidents/{incident_id}")(inc_a)["data"]["status"] == "AWAITING_APPROVAL"
    plan_a = store.get_latest_plan(inc_a)
    assert plan_a is not None
    _route(app, "/api/v1/incidents/{incident_id}/approvals", "POST")(
        inc_a, ApprovalRequest(plan_id=plan_a.id, decision="approve", actor="sre-lead", rationale="Confirmed hotfix revert")
    )
    tick3 = _route(app, "/api/v1/autonomous/tick", "POST")(
        AutonomousTickRequest(emit_baseline=True, force_inject=False)
    )["data"]
    assert inc_a in tick3["commander"]["executed"]
    assert inc_a in tick3["commander"]["verified"]
    assert _route(app, "/api/v1/incidents/{incident_id}")(inc_a)["data"]["verification"]["recovered"] is True

    # Default simulator interval is 60s (1 incident per minute) & autonomous feed returns generated runs
    fresh_store = SqlAlchemyAuditStore("sqlite:///:memory:", create_schema=True)
    assert fresh_store.get_autonomous_config()["interval_seconds"] == 60.0
    feed = _route(app, "/api/v1/autonomous/feed")(limit=10)
    assert feed["success"] is True and len(feed["data"]) >= 2
    assert feed["data"][0]["action"] is not None
    assert feed["data"][0]["verification"]["recovered"] is True


def test_autonomy_policies_l0_l1_l2_l3_and_simultaneous_incidents(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    db_url = f"sqlite:///{(tmp_path / 'policies.db').as_posix()}"
    store = SqlAlchemyAuditStore(db_url, create_schema=True)
    orch = AutonomousOrchestrator(store, gemini_client=None)

    # L0 / kill switch halts investigation cleanly
    store.set_kill_switch(True, actor="ops")
    r_l0 = orch.run_once(emit_baseline=True, force_inject=True, scenario_id="A")
    inc_l0 = r_l0["detected_incidents"][0]
    assert store.get_incident(inc_l0).status == IncidentStatus.DETECTED  # type: ignore[union-attr]
    assert store.list_agent_runs(inc_l0)[0]["status"] == "halted"

    # L1 investigates and holds at AWAITING_APPROVAL (requires human approval)
    store.set_kill_switch(False, actor="ops")
    store.set_autonomy(AutonomyLevel.L1, actor="ops")
    r_l1 = orch.run_once(emit_baseline=True, force_inject=True, scenario_id="C")
    inc_l1 = r_l1["detected_incidents"][0]
    assert store.get_incident(inc_l1).status == IncidentStatus.AWAITING_APPROVAL  # type: ignore[union-attr]
    assert not store.list_saga_steps(inc_l1)

    # Simultaneous incidents: inject D and I back-to-back without duplicating runs
    store.set_autonomy(AutonomyLevel.L3, actor="ops")
    from cha_bagan.adapters.simulation import inject_fault_blueprint

    sim1 = inject_fault_blueprint(store, scenario_id="D", mode="randomized")
    sim2 = inject_fault_blueprint(store, scenario_id="I", mode="randomized")
    detected = orch.monitor.scan_and_detect()
    assert len(detected) == 2
    assert store.get_simulation_run(sim1["id"])["incident_id"] in detected  # type: ignore[index]
    assert store.get_simulation_run(sim2["id"])["incident_id"] in detected  # type: ignore[index]

    cmd1 = orch.commander.process_cycle()
    cmd2 = orch.commander.process_cycle()
    for d_id in detected:
        assert d_id in cmd1["executed"]
        assert d_id not in cmd2["investigated"]
        assert d_id not in cmd2["executed"]
        assert len(store.list_saga_steps(d_id)) == 1


def test_all_nine_currently_supported_scenarios_autonomous_matrix(tmp_path, monkeypatch) -> None:
    """Verify all 9 currently supported scenarios (A, B, C, D, F, G, I, Q, R) run end-to-end autonomously."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert SUPPORTED_AUTONOMOUS_SCENARIOS == ("A", "B", "C", "D", "F", "G", "I", "Q", "R")

    results: dict[str, IncidentStatus] = {}
    for sid in SUPPORTED_AUTONOMOUS_SCENARIOS:
        db_url = f"sqlite:///{(tmp_path / f'sc_{sid}.db').as_posix()}"
        store = SqlAlchemyAuditStore(db_url, create_schema=True)
        seed_demo_incidents(store, per_scenario=1)  # Verify seeded records remain untouched
        seed_before = [i.status for i in store.list_incidents() if i.id.startswith("INC-DEMO-")]

        store.set_autonomy(AutonomyLevel.L3, actor="test-matrix")
        orch = AutonomousOrchestrator(store, gemini_client=None)
        tick = orch.run_once(emit_baseline=True, force_inject=True, scenario_id=sid)

        assert len(tick["detected_incidents"]) == 1, f"Scenario {sid} failed monitor detection"
        inc_id = tick["detected_incidents"][0]
        inc = store.get_incident(inc_id)
        assert inc is not None
        results[sid] = inc.status

        # Seeded scenarios untouched
        assert [i.status for i in store.list_incidents() if i.id.startswith("INC-DEMO-")] == seed_before

        # Check scenario-specific architectural guarantees:
        if sid in {"D", "I", "Q"}:
            # Older/automated changes at L3 execute automatically & verify recovery
            assert inc.status == IncidentStatus.VERIFYING, f"Scenario {sid} expected VERIFYING, got {inc.status}"
            ver = store.get_incident_bundle(inc_id)["verification"]  # type: ignore[index]
            assert ver is not None and ver["recovered"] is True
            if sid == "Q":
                ag = store.list_agent_runs(inc_id)[0]
                assert len(ag["injection_flags"]) >= 1
        elif sid in {"A", "B", "C", "F"}:
            # Recent human/emergency commits (<30m recency) legitimately hold at AWAITING_APPROVAL even under L3
            assert inc.status == IncidentStatus.AWAITING_APPROVAL, f"Scenario {sid} expected AWAITING_APPROVAL, got {inc.status}"
        elif sid == "G":
            # GitOps self-heal ownership escalates safely
            assert inc.status == IncidentStatus.ESCALATED
        elif sid == "R":
            # Fault replay outputs rejected & loop budget escalated
            assert inc.status == IncidentStatus.ESCALATED

    # Also test human approval on Scenario F completes action + independent verification
    app = create_app(f"sqlite:///{(tmp_path / 'sc_F.db').as_posix()}", seed=False, autonomous=False)
    f_inc = next(i for i in app.state.store.list_incidents() if i.id.startswith("INC-AUTO-"))
    f_plan = app.state.store.get_latest_plan(f_inc.id)
    assert f_plan is not None
    _route(app, "/api/v1/incidents/{incident_id}/approvals", "POST")(
        f_inc.id, ApprovalRequest(plan_id=f_plan.id, decision="approve", actor="sre-lead", rationale="Confirmed safe rollback")
    )
    app.state.orchestrator.run_once(emit_baseline=False, force_inject=False)
    assert app.state.store.get_incident(f_inc.id).status == IncidentStatus.VERIFYING
    assert app.state.store.get_incident_bundle(f_inc.id)["verification"]["recovered"] is True

    assert set(results.keys()) == set(SUPPORTED_AUTONOMOUS_SCENARIOS)


def test_run_isolation_and_distinct_scenario_detections(tmp_path, monkeypatch) -> None:
    """Verify seeded Scenario A rows never leak into other runs and all 9 scenarios produce distinct detections/causes."""
    from datetime import UTC, datetime

    from cha_bagan.adapters.seed import seed_from_fixtures
    from cha_bagan.adapters.tool_dispatcher import ToolDispatcher
    from cha_bagan.domain.models import Severity

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    db_url = f"sqlite:///{(tmp_path / 'isolated.db').as_posix()}"
    store = SqlAlchemyAuditStore(db_url, create_schema=True)
    seed_from_fixtures(store)
    seed_demo_incidents(store, per_scenario=1)
    # Also simulate baseline unscoped observation emitted at global clock
    store.save_observation(
        "UNSCOPED-LEAK-MET",
        "metric",
        "payments-api",
        datetime(2020, 1, 1, tzinfo=UTC),
        {"evidence_id": "MET-LEAK-A", "name": "envoy_cluster_upstream_rq_pending_overflow", "value": 9999.0},
        run_id=None,
        phase="pre_action",
    )

    store.set_autonomy(AutonomyLevel.L2, actor="test-isolation")
    orch = AutonomousOrchestrator(store, gemini_client=None)

    seen_targets: dict[str, str] = {}
    seen_severities: dict[str, Severity] = {}
    seen_summaries: dict[str, str] = {}
    for sid in ("A", "B", "C", "D", "F", "G", "I", "Q", "R"):
        tick = orch.run_once(emit_baseline=True, force_inject=True, scenario_id=sid)
        inc_id = tick["detected_incidents"][0]
        inc = store.get_incident(inc_id)
        sim = store.get_simulation_run_for_incident(inc_id)
        assert inc is not None and sim is not None

        # Zero unscoped leakage into simulation run
        run_obs = store.list_observations(run_id=sim["id"], phase="pre_action", limit=200)
        assert all(o["run_id"] == sim["id"] for o in run_obs)
        assert not any(o["id"] == "UNSCOPED-LEAK-MET" for o in run_obs)
        run_revs = store.list_revisions(run_id=sim["id"], limit=50)
        if sid in {"B", "C", "D"}:
            assert not any(r.object_name == "ledger-service" and r.id.startswith("CFG-") for r in run_revs)

        seen_severities[sid] = inc.severity
        seen_summaries[sid] = inc.summary
        if inc.attributed_cause:
            seen_targets[sid] = f"{inc.attributed_cause.get('object_kind')}/{inc.attributed_cause.get('object_name')}"

    assert seen_severities["B"] == Severity.SEV_2
    assert seen_severities["C"] == Severity.SEV_2
    assert seen_severities["A"] == Severity.SEV_1
    assert seen_severities["I"] == Severity.SEV_1
    assert seen_targets["B"] == "DestinationRule/ledger-service-canary"
    assert seen_targets["C"] == "EnvoyFilter/gateway-local-ratelimit"
    assert seen_targets["D"] == "VirtualService/payments-to-ledger"
    assert len({seen_summaries["A"], seen_summaries["B"], seen_summaries["C"], seen_summaries["D"], seen_summaries["G"]}) == 5

    # Verify ToolDispatcher accepts retrieved RAG chunks and still blocks invented IDs
    disp = ToolDispatcher(store=store, incident_id="INC-001", run_id=None)
    rag_res = disp.dispatch("search_knowledge", {"query": "DestinationRule UO overflow", "top_k": 2})
    chunk_id = rag_res["data"]["chunks"][0]["chunk_id"]
    ok_prop = disp.dispatch(
        "propose_attribution",
        {
            "disposition": "propose",
            "symptom_service": "payments-api",
            "mechanism": "UO",
            "support_ids": [chunk_id],
            "summary": "RAG supported",
        },
    )
    assert ok_prop["ok"] is True
    bad_prop = disp.dispatch(
        "propose_attribution",
        {
            "disposition": "propose",
            "symptom_service": "payments-api",
            "mechanism": "UO",
            "support_ids": ["KB-INVENTED-999"],
            "summary": "Hallucinated ID",
        },
    )
    assert bad_prop["ok"] is False


def test_creative_mesh_incidents_healthy_defaults_topology_intervals_and_smtp(tmp_path, monkeypatch) -> None:
    """Verify healthy-by-default services, creative multi-service mesh faults & non-problem ticks, 1/2/5/10m intervals, and SMTP alerts."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("SMTP_HOST", raising=False)
    db_url = f"sqlite:///{(tmp_path / 'creative.db').as_posix()}"
    app = create_app(db_url, seed=False, autonomous=False)

    # 1. With zero incidents, ALL services & topology nodes are ready/healthy by default (never payments-api stuck degraded)
    svcs_before = _route(app, "/api/v1/services")()["data"]
    assert all(s["readiness"] == "ready" for s in svcs_before)
    topo_before = _route(app, "/api/v1/topology")()["data"]
    assert all(n["status"] == "healthy" for n in topo_before["nodes"])
    assert all(e["note"] is None for e in topo_before["edges"])

    # 2. Interval presets (1, 2, 5, 10 mins)
    for sec in (60.0, 120.0, 300.0, 600.0):
        cfg = _route(app, "/api/v1/autonomous/config", "POST")(
            AutonomousConfigRequest(interval_seconds=sec)
        )["data"]
        assert cfg["interval_seconds"] == sec

    # 3. Run multiple creative cycles -> produces both healthy non-problem checks AND multi-service mesh faults
    observed_services: set[str] = set()
    non_problem_seen = False
    for _ in range(18):
        tick = _route(app, "/api/v1/autonomous/tick", "POST")(
            AutonomousTickRequest(emit_baseline=True, force_inject=True, scenario_id="CREATIVE")
        )["data"]
        if not tick["detected_incidents"]:
            non_problem_seen = True
        else:
            inc = app.state.store.get_incident(tick["detected_incidents"][0])
            assert inc is not None
            observed_services.update(inc.blast_radius)
    assert len(observed_services - {"gateway-edge", "payments-api", "ledger-service"}) >= 1 or len(observed_services) >= 3
    assert non_problem_seen or len(observed_services) >= 3

    # 4. Topology reflects currently active affected mesh nodes & edges dynamically
    topo_after = _route(app, "/api/v1/topology")()["data"]
    assert any(n["status"] in {"degraded", "critical"} for n in topo_after["nodes"])
    assert any(e["note"] is not None for e in topo_after["edges"])

    # 5. SMTP status + mock send path
    smtp_status = _route(app, "/api/v1/controls/smtp")()["data"]
    assert smtp_status["configured"] is False
    smtp_res = _route(app, "/api/v1/controls/smtp/test", "POST")()["data"]
    assert smtp_res["sent"] is False and smtp_res["status"] == "not_configured"

    import smtplib

    from cha_bagan.adapters.email_service import SmtpConfig, SmtpEmailService

    sent_msgs: list[tuple[str, str]] = []

    class FakeSmtp:
        def __init__(self, host, port, timeout=15):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def ehlo(self):
            pass

        def starttls(self):
            pass

        def login(self, user, pw):
            pass

        def send_message(self, msg):
            html_part = msg.get_body(preferencelist=("html",))
            sent_msgs.append((msg["Subject"], html_part.get_content() if html_part else ""))

    monkeypatch.setattr(smtplib, "SMTP", FakeSmtp)
    svc = SmtpEmailService(
        SmtpConfig(
            host="smtp.example.com",
            port=587,
            username="ops@example.com",
            password="secret",
            from_email="ops@example.com",
            recipients=["oncall@example.com"],
            use_tls=True,
            use_ssl=False,
        )
    )
    res = svc.send_incident_notification("incident.detected", {"incident_id": "INC-1", "severity": "SEV-1", "summary": "kyc pool full"})
    assert res["sent"] is True
    assert len(sent_msgs) == 1
    assert "Plus Jakarta Sans" in sent_msgs[0][1]
    assert "IBM Plex Mono" in sent_msgs[0][1]
    assert "INC-1" in sent_msgs[0][1]

    # Selective outbox email policy: skip SEV-2 detection & recovery.verified; send SEV-1, approval.requested, unusual.activity, incident.escalated
    orch = AutonomousOrchestrator(app.state.store, gemini_client=None, email_service=svc)
    sent_msgs.clear()
    orch._handle_outbox_event({"event_type": "incident.detected", "payload": {"incident_id": "INC-X", "severity": "SEV-2", "summary": "minor"}})
    orch._handle_outbox_event({"event_type": "recovery.verified", "payload": {"incident_id": "INC-X", "severity": "SEV-1", "summary": "recovered"}})
    assert len(sent_msgs) == 0
    orch._handle_outbox_event({"event_type": "incident.detected", "payload": {"incident_id": "INC-1", "severity": "SEV-1", "summary": "critical"}})
    orch._handle_outbox_event({"event_type": "approval.requested", "payload": {"incident_id": "INC-2", "severity": "SEV-2", "summary": "needs approval"}})
    orch._handle_outbox_event({"event_type": "unusual.activity", "payload": {"incident_id": "INC-3", "severity": "SEV-1", "summary": "prompt injection"}})
    orch._handle_outbox_event({"event_type": "incident.escalated", "payload": {"incident_id": "INC-4", "severity": "SEV-1", "summary": "escalated"}})
    assert len(sent_msgs) == 4


