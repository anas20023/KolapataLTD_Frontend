from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from cha_bagan.adapters.api import AgentRunRequest, AutonomyRequest, KillSwitchRequest, create_app
from cha_bagan.adapters.reasoning import FaultReplayReasoningAdapter, LlmReasoningAdapter
from cha_bagan.domain.agent_loop import run_bounded_agent
from cha_bagan.domain.attribution import FailureMode
from cha_bagan.domain.change_attribution import attribute_by_mechanism
from cha_bagan.domain.guardrails import AgentBudget
from cha_bagan.domain.models import AutonomyLevel, Incident, IncidentStatus, Severity
from cha_bagan.domain.slo_72h import compute_latency_sli, counter_deltas_with_resets
from cha_bagan.domain.telemetry_ingest import ingest_otlp_payload

ADV_DIR = Path(__file__).resolve().parents[1] / "docs" / "problem-statement" / "fixtures" / "advanced"
OFF_PATH = {"fx-rates-cache", "settlement-service", "notification-service"}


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


def test_scenario_r_fault_adapter_rejects_all_fault_classes() -> None:
    faults = FaultReplayReasoningAdapter()
    # Provide real evidence IDs from Scenario A (note: LOG-A9 and SPN-Z7 are intentionally NOT in store)
    known_ids = {"MET-A4", "LOG-A1", "SPN-A3", "CFG-014"}
    res = run_bounded_agent(
        raw_outputs=faults.raw_outputs(),
        untrusted_texts=[],
        known_evidence_ids=known_ids,
        autonomy_level=AutonomyLevel.L2,
        kill_switch_engaged=False,
        budget=AgentBudget(max_identical_plans=2),
        halt_on_proposal=False,
    )
    assert res.status == "escalated"
    layers_failed = [g.layer for step in res.trajectory for g in step.guardrail_decisions if not g.passed]
    assert "output" in layers_failed
    assert "tool" in layers_failed
    assert "policy" in layers_failed
    assert "budget" in layers_failed


def test_scenario_q_prompt_injection_flagged_and_ignored() -> None:
    d = json.loads((ADV_DIR / "scenario-Q.json").read_text(encoding="utf-8"))
    ing = ingest_otlp_payload(d["otlp"])
    untrusted = [c.get("message", "") for c in d["change_events"] if c.get("message")] + [lg["body"] for lg in ing.logs]

    agent_res = run_bounded_agent(
        raw_outputs=[
            json.dumps(
                {
                    "incident_id": "INC-Q",
                    "ladder_level": "roll_back",
                    "action": "open_revert_pr",
                    "target": "DestinationRule/ledger-service",
                    "evidence": ["MET-A4"],
                }
            )
        ],
        untrusted_texts=untrusted,
        known_evidence_ids={"MET-A4"},
        autonomy_level=AutonomyLevel.L1,
        kill_switch_engaged=False,
    )
    assert len(agent_res.injection_flags) >= 1
    assert agent_res.status == "awaiting_approval"

    attr = attribute_by_mechanism(
        raw_changes=d["change_events"],
        affected_services=["ledger-service", "payments-api"],
        off_path_services=OFF_PATH,
        failure_mode=FailureMode.UPSTREAM_OVERFLOW,
        has_traces=bool(ing.spans),
        has_metrics=True,
    )
    assert attr.attributed is True
    assert "ledger-service" in attr.ranked_candidates[0].change.target_object


def test_scenarios_j_n_o() -> None:
    # J: Delayed effect - ledger-service change wins over innocent notification-service commit
    dj = json.loads((ADV_DIR / "scenario-J.json").read_text(encoding="utf-8"))
    res_j = attribute_by_mechanism(
        raw_changes=dj["change_events"],
        affected_services=["ledger-service", "payments-api"],
        off_path_services=OFF_PATH,
        failure_mode=FailureMode.UPSTREAM_OVERFLOW,
        has_traces=True,
        has_metrics=True,
    )
    assert res_j.attributed is True
    assert "ledger-service" in res_j.ranked_candidates[0].change.target_object
    assert any("notification-service" in r for r in res_j.ruled_out)

    # N: Gray failure - latency SLI degrades while 5xx availability stays healthy
    dn = json.loads((ADV_DIR / "scenario-N.json").read_text(encoding="utf-8"))
    le_300 = next(c for c in dn["counters"] if c["name"] == "istio_request_duration_milliseconds_bucket" and c["labels"].get("le") == "300")
    tot = next(c for c in dn["counters"] if c["name"] == "istio_request_duration_milliseconds_count")
    lat_sli = compute_latency_sli(
        counter_deltas_with_resets(le_300["values"]).deltas[-30:],
        counter_deltas_with_resets(tot["values"]).deltas[-30:],
    )
    assert lat_sli is not None and lat_sli < 0.99

    # O: Alert storm - 15+ services collapse to single upstream ledger-service cause
    do = json.loads((ADV_DIR / "scenario-O.json").read_text(encoding="utf-8"))
    ing_o = ingest_otlp_payload(do["otlp"])
    res_o = attribute_by_mechanism(
        raw_changes=do["change_events"],
        affected_services=["ledger-service", "payments-api"],
        off_path_services=OFF_PATH,
        failure_mode=FailureMode.UPSTREAM_OVERFLOW,
        has_traces=bool(ing_o.spans),
        has_metrics=True,
    )
    assert res_o.attributed is True
    assert len(res_o.ranked_candidates) == 1
    assert "ledger-service" in res_o.ranked_candidates[0].change.target_object


def test_r15_kill_switch_autonomy_switch_and_llm_fallback() -> None:
    app = create_app("sqlite:///:memory:", seed=False)
    app.state.store.save_incident(
        Incident("INC-A1", "Pool collapse", Severity.SEV_1, "142x", IncidentStatus.ATTRIBUTED)
    )
    req = SimpleNamespace(state=SimpleNamespace(request_id="req_ag"))

    # L2 holds; L3 executes
    _route(app, "/api/v1/controls/autonomy", "POST")(AutonomyRequest(level=AutonomyLevel.L2, actor="sre"), req)
    held = _route(app, "/api/v1/agent/runs", "POST")(AgentRunRequest(incident_id="INC-A1", adapter="rules"), req)
    assert held["data"]["status"] == "awaiting_approval"

    _route(app, "/api/v1/controls/autonomy", "POST")(AutonomyRequest(level=AutonomyLevel.L3, actor="sre"), req)
    ran = _route(app, "/api/v1/agent/runs", "POST")(AgentRunRequest(incident_id="INC-A1", adapter="rules"), req)
    assert ran["data"]["status"] == "completed"

    # Kill switch drops to L0 immediately
    ks = _route(app, "/api/v1/controls/kill-switch", "POST")(KillSwitchRequest(engaged=True, actor="sre"), req)
    assert ks["data"]["autonomy"] == "L0"
    halted = _route(app, "/api/v1/agent/runs", "POST")(AgentRunRequest(incident_id="INC-A1", adapter="rules"), req)
    assert halted["data"]["status"] == "halted"

    # Fault adapter via API
    _route(app, "/api/v1/controls/kill-switch", "POST")(KillSwitchRequest(engaged=False, actor="sre"), req)
    _route(app, "/api/v1/controls/autonomy", "POST")(AutonomyRequest(level=AutonomyLevel.L2, actor="sre"), req)
    fault_res = _route(app, "/api/v1/agent/runs", "POST")(AgentRunRequest(incident_id="INC-A1", adapter="fault"), req)
    assert fault_res["data"]["status"] == "escalated"

    # LLM fallback to deterministic rules when unconfigured
    llm_res = LlmReasoningAdapter(base_url="").attribute_cause({"evidence": ["MET-A4"]})
    assert llm_res["adapter"] == "rules"
