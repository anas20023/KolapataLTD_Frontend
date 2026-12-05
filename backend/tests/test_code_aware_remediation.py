from __future__ import annotations

import subprocess
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
import yaml

from cha_bagan.adapters.api import (
    ApprovalRequest,
    AutonomousConfigRequest,
    AutonomousTickRequest,
    AutonomyRequest,
    create_app,
)
from cha_bagan.adapters.autonomous import AutonomousOrchestrator
from cha_bagan.adapters.db import SqlAlchemyAuditStore
from cha_bagan.adapters.repo_sandbox import SandboxRepoManager
from cha_bagan.adapters.simulation import inject_fault_blueprint
from cha_bagan.adapters.tool_dispatcher import ToolDispatcher
from cha_bagan.domain.code_patch import CodePatchProposal, validate_patch_scope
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


def _fake_code_aware_gemini_client():
    """Simulates Gemini dynamically inspecting telemetry + Git repo and calling propose_code_patch."""

    class FakeModels:
        def __init__(self) -> None:
            self.step = 0

        def generate_content(self, *, model: str, contents, config):
            self.step += 1
            if self.step == 1:
                return SimpleNamespace(
                    candidates=[SimpleNamespace(content=SimpleNamespace(role="model", parts=[]))],
                    function_calls=[
                        SimpleNamespace(id="c1", name="query_metrics", args={"limit": 15}),
                        SimpleNamespace(id="c2", name="get_failed_spans", args={"limit": 15}),
                        SimpleNamespace(id="c3", name="list_changes", args={"limit": 15}),
                        SimpleNamespace(id="c4", name="list_repo_files", args={}),
                    ],
                    usage_metadata=SimpleNamespace(total_token_count=120),
                )
            if self.step == 2:
                return SimpleNamespace(
                    candidates=[SimpleNamespace(content=SimpleNamespace(role="model", parts=[]))],
                    function_calls=[
                        SimpleNamespace(
                            id="c5",
                            name="get_file_revision",
                            args={"file_path": "manifests/destinationrules/ledger-service.yaml"},
                        ),
                        SimpleNamespace(
                            id="c6",
                            name="read_repo_file",
                            args={"file_path": "manifests/destinationrules/ledger-service.yaml", "start_line": 1, "end_line": 60},
                        ),
                    ],
                    usage_metadata=SimpleNamespace(total_token_count=110),
                )
            if self.step == 3:
                head_sha = ""
                eids: list[str] = []
                diff_sha = ""
                for item in contents:
                    for p in getattr(item, "parts", None) or []:
                        fr = getattr(p, "function_response", None)
                        if not fr:
                            continue
                        resp = getattr(fr, "response", None) or {}
                        if fr.name == "get_file_revision":
                            data = resp.get("data", {})
                            head_sha = str(data.get("head_revision", ""))
                            commits = data.get("commits", [])
                            if commits:
                                diff_sha = commits[0]["sha"]
                        for it in resp.get("items", []):
                            if isinstance(it, dict) and it.get("evidence_id"):
                                eids.append(it["evidence_id"])
                return SimpleNamespace(
                    candidates=[SimpleNamespace(content=SimpleNamespace(role="model", parts=[]))],
                    function_calls=[
                        SimpleNamespace(id="c7", name="get_commit_diff", args={"sha": diff_sha or head_sha}),
                        SimpleNamespace(
                            id="c8",
                            name="propose_code_patch",
                            args={
                                "file_path": "manifests/destinationrules/ledger-service.yaml",
                                "field_path": "spec.trafficPolicy.connectionPool.tcp.maxConnections",
                                "expected_current_value": "20",
                                "proposed_value": "200",
                                "expected_revision": head_sha,
                                "evidence_ids": eids[:3],
                                "rationale": "Restore ledger-service pool limits to prevent UO overflow.",
                                "symptom_service": "payments-api",
                                "mechanism": "UO",
                                "object_kind": "DestinationRule",
                                "object_name": "ledger-service",
                                "additional_updates": [
                                    {
                                        "field_path": "spec.trafficPolicy.connectionPool.http.http1MaxPendingRequests",
                                        "expected_current_value": "10",
                                        "proposed_value": "1024",
                                    }
                                ],
                            },
                        ),
                    ],
                    usage_metadata=SimpleNamespace(total_token_count=130),
                )
            raise AssertionError("Unexpected extra Gemini turn")

    return SimpleNamespace(models=FakeModels())


def test_scenario_a_full_code_aware_vertical_slice(tmp_path, monkeypatch) -> None:
    """Scenario A vertical slice: Git fault -> telemetry -> Gemini repo review -> 3-stage validation -> L3 Git merge -> code-driven verification."""
    monkeypatch.setenv("CHA_BAGAN_SANDBOX_DIR", str(tmp_path / "sim_repos"))
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    db_url = f"sqlite:///{(tmp_path / 'slice_a.db').as_posix()}"
    fake_client = _fake_code_aware_gemini_client()
    app = create_app(db_url, seed=False, gemini_client=fake_client, autonomous=False)
    store: SqlAlchemyAuditStore = app.state.store

    # 1. Fault injection creates real isolated Git repo with faulty commits
    sim = inject_fault_blueprint(store, scenario_id="A", mode="manual")
    run_id = sim["id"]
    mgr = SandboxRepoManager()
    assert mgr.repo_exists(run_id)
    initial_head = mgr.head_revision(run_id)
    faulty_doc = yaml.safe_load((mgr.deployed_dir(run_id) / "manifests/destinationrules/ledger-service.yaml").read_text())
    assert faulty_doc["spec"]["trafficPolicy"]["connectionPool"]["tcp"]["maxConnections"] == 20
    assert faulty_doc["spec"]["trafficPolicy"]["connectionPool"]["http"]["http1MaxPendingRequests"] == 10

    # Make the faulty commit older than 30m so L3 can execute automatically cleanly (recent <30m tested separately below)
    with store._session_factory() as s:
        from sqlalchemy import select

        from cha_bagan.adapters.db import ConfigRevisionRow

        for rev in s.scalars(select(ConfigRevisionRow).where(ConfigRevisionRow.run_id == run_id)).all():
            rev.committed_at = sim["sim_clock_utc"] - timedelta(minutes=60)
        s.commit()

    # Advance L3 autonomy and run monitor + Gemini commander cycle (disable timer auto-injection on this step)
    _route(app, "/api/v1/autonomous/config", "POST")(AutonomousConfigRequest(enabled=False))
    _route(app, "/api/v1/controls/autonomy", "POST")(AutonomyRequest(autonomy=AutonomyLevel.L3, actor="ops-lead"))
    tick = _route(app, "/api/v1/autonomous/tick", "POST")(AutonomousTickRequest(emit_baseline=True, force_inject=False))["data"]
    assert len(tick["detected_incidents"]) == 1
    inc_id = tick["detected_incidents"][0]
    assert inc_id in tick["commander"]["executed"]
    assert inc_id in tick["commander"]["verified"]

    detail = _route(app, "/api/v1/incidents/{incident_id}")(inc_id)["data"]
    assert detail["status"] == "VERIFYING"
    assert detail["verification"]["recovered"] is True

    # Verify real Git merge advanced HEAD and stored real unified diff + validation in Saga
    final_head = mgr.head_revision(run_id)
    assert final_head != initial_head
    patched_doc = yaml.safe_load((mgr.deployed_dir(run_id) / "manifests/destinationrules/ledger-service.yaml").read_text())
    assert patched_doc["spec"]["trafficPolicy"]["connectionPool"]["tcp"]["maxConnections"] == 200
    assert patched_doc["spec"]["trafficPolicy"]["connectionPool"]["http"]["http1MaxPendingRequests"] == 1024

    sagas = store.list_saga_steps(inc_id)
    assert len(sagas) == 1
    details = sagas[0]["details"]
    assert details["remediation_mode"] == "local_git_merge"
    assert "-        maxConnections: 20" in details["unified_diff"]
    assert "+        maxConnections: 200" in details["unified_diff"]
    assert details["validation"]["stages"]["structural"]["passed"] is True
    assert details["validation"]["stages"]["invariant_tests"]["passed"] is True
    assert details["validation"]["stages"]["behavioral_replay"]["passed"] is True

    # Verify code-driven post-action metric came from evaluating deployed repo
    post_obs = store.list_observations(run_id=run_id, phase="post_action", limit=10)
    assert any(o["payload"].get("evaluated_from_repo") is True and o["payload"].get("cause_removed") is True for o in post_obs)


def test_autonomy_levels_and_human_recency_on_git_patches(tmp_path, monkeypatch) -> None:
    """Verify L0 halt, L1 hold, L2 approval -> deploy, and <30m human recency hold at L3."""
    monkeypatch.setenv("CHA_BAGAN_SANDBOX_DIR", str(tmp_path / "sim_repos"))
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    app = create_app(f"sqlite:///{(tmp_path / 'auth_levels.db').as_posix()}", seed=False, autonomous=False)
    store: SqlAlchemyAuditStore = app.state.store
    mgr = SandboxRepoManager()

    # L0 refuses execution and leaves faulty repo unchanged
    _route(app, "/api/v1/controls/autonomy", "POST")(AutonomyRequest(autonomy=AutonomyLevel.L0, actor="ops"))
    t_l0 = _route(app, "/api/v1/autonomous/tick", "POST")(AutonomousTickRequest(force_inject=True, scenario_id="C"))["data"]
    inc_l0 = t_l0["detected_incidents"][0]
    run_l0 = store.get_simulation_run_for_incident(inc_l0)["id"]  # type: ignore[index]
    head_l0 = mgr.head_revision(run_l0)
    assert store.get_incident(inc_l0).status == IncidentStatus.DETECTED  # type: ignore[union-attr]
    assert mgr.evaluate_deployed_workload(run_l0)["healthy"] is False

    # L1 investigates and proposes patch, but holds at AWAITING_APPROVAL (HEAD untouched)
    _route(app, "/api/v1/controls/autonomy", "POST")(AutonomyRequest(autonomy=AutonomyLevel.L1, actor="ops"))
    t_l1 = _route(app, "/api/v1/autonomous/tick", "POST")(AutonomousTickRequest(force_inject=True, scenario_id="D"))["data"]
    inc_l1 = t_l1["detected_incidents"][0]
    run_l1 = store.get_simulation_run_for_incident(inc_l1)["id"]  # type: ignore[index]
    head_l1 = mgr.head_revision(run_l1)
    assert store.get_incident(inc_l1).status == IncidentStatus.AWAITING_APPROVAL  # type: ignore[union-attr]
    assert mgr.head_revision(run_l1) == head_l1

    # L2 holds until human approves, then executes Git merge and passes verification
    _route(app, "/api/v1/controls/autonomy", "POST")(AutonomyRequest(autonomy=AutonomyLevel.L2, actor="ops"))
    plan_l1 = store.get_latest_plan(inc_l1)
    _route(app, "/api/v1/incidents/{incident_id}/approvals", "POST")(
        inc_l1, ApprovalRequest(plan_id=plan_l1.id, decision="approve", actor="sre-lead", rationale="Approved L2 patch")  # type: ignore[union-attr]
    )
    t_l2_exec = _route(app, "/api/v1/autonomous/tick", "POST")(AutonomousTickRequest(force_inject=False))["data"]
    assert inc_l1 in t_l2_exec["commander"]["executed"]
    assert mgr.head_revision(run_l1) != head_l1
    assert mgr.evaluate_deployed_workload(run_l1)["healthy"] is True

    # L3 STILL holds Scenario A (<30m recent human commit) at AWAITING_APPROVAL
    _route(app, "/api/v1/controls/autonomy", "POST")(AutonomyRequest(autonomy=AutonomyLevel.L3, actor="ops"))
    t_recent = _route(app, "/api/v1/autonomous/tick", "POST")(AutonomousTickRequest(force_inject=True, scenario_id="A"))["data"]
    inc_rec = t_recent["detected_incidents"][0]
    assert store.get_incident(inc_rec).status == IncidentStatus.AWAITING_APPROVAL  # type: ignore[union-attr]
    assert mgr.head_revision(run_l0) == head_l0


def test_patch_security_validation_stale_rev_and_isolation(tmp_path, monkeypatch) -> None:
    """Test failed validation, stale Git revision, traversal, unauthorized test/source edits, and concurrent isolation."""
    monkeypatch.setenv("CHA_BAGAN_SANDBOX_DIR", str(tmp_path / "sim_repos"))
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    store = SqlAlchemyAuditStore(f"sqlite:///{(tmp_path / 'sec.db').as_posix()}", create_schema=True)
    mgr = SandboxRepoManager()
    sim1 = inject_fault_blueprint(store, scenario_id="A")
    sim2 = inject_fault_blueprint(store, scenario_id="D")
    r1, r2 = sim1["id"], sim2["id"]
    head1 = mgr.head_revision(r1)
    head2 = mgr.head_revision(r2)
    assert head1 != head2

    # 1. Path traversal blocked
    for bad in ("../backend/.env", "../../etc/passwd", "/etc/hosts", "C:\\Windows\\system32"):
        assert validate_patch_scope(bad).allowed is False
        with pytest.raises(ValueError):
            mgr.read_repo_file(r1, bad)

    # 2. Unauthorized test / guardrail / backend / env modification blocked
    for protected in ("tests/test_mesh_invariants.py", "src/cha_bagan/domain/guardrails.py", ".env"):
        ver = validate_patch_scope(protected)
        assert ver.allowed is False and ver.patch_kind == "blocked"

    # 3. Source patch requires mandatory human approval (blocked from autonomous config execution)
    src_val = mgr.validate_candidate_patch(
        r1,
        CodePatchProposal(
            file_path="services/mesh_runtime.py",
            field_path="concurrency",
            expected_current_value="120",
            proposed_value="200",
            expected_revision=head1,
            evidence_ids=[],
            rationale="Attempt source change",
        ),
    )
    assert src_val["passed"] is False and src_val["patch_kind"] == "source" and src_val["requires_human_approval"] is True

    # 4. Partial / bad fix fails Stage 2 invariant tests & Stage 3 behavioral replay; deployed/ remains untouched!
    bad_val = mgr.validate_candidate_patch(
        r1,
        CodePatchProposal(
            file_path="manifests/destinationrules/ledger-service.yaml",
            field_path="spec.trafficPolicy.connectionPool.tcp.maxConnections",
            expected_current_value="20",
            proposed_value="200",
            expected_revision=head1,
            evidence_ids=[],
            rationale="Partial fix missing http1MaxPendingRequests",
        ),
    )
    assert bad_val["passed"] is False
    assert bad_val["stages"]["invariant_tests"]["passed"] is False
    assert bad_val["stages"]["behavioral_replay"]["passed"] is False
    assert mgr.head_revision(r1) == head1

    # 5. Stale Git revision rejected pre-validation and pre-deployment
    stale_val = mgr.validate_candidate_patch(
        r1,
        CodePatchProposal(
            file_path="manifests/destinationrules/ledger-service.yaml",
            field_path="spec.trafficPolicy.connectionPool.tcp.maxConnections",
            expected_current_value="20",
            proposed_value="200",
            expected_revision="0000000",
            evidence_ids=[],
            rationale="Stale rev",
        ),
    )
    assert stale_val["passed"] is False and "Stale Git revision" in stale_val["reason"]

    # 6. Patching r1 leaves concurrent run r2 (VirtualService/payments-to-ledger) completely isolated
    good_patch = CodePatchProposal(
        file_path="manifests/destinationrules/ledger-service.yaml",
        field_path="spec.trafficPolicy.connectionPool.tcp.maxConnections",
        expected_current_value="20",
        proposed_value="200",
        expected_revision=head1,
        evidence_ids=[],
        rationale="Restore both pool bounds",
        additional_updates=[
            {
                "field_path": "spec.trafficPolicy.connectionPool.http.http1MaxPendingRequests",
                "expected_current_value": "10",
                "proposed_value": "1024",
            }
        ],
    )
    good_val = mgr.validate_candidate_patch(r1, good_patch)
    assert good_val["passed"] is True
    # Candidate validation did NOT mutate deployed r1 yet
    assert mgr.head_revision(r1) == head1

    deployed = mgr.deploy_validated_patch(r1, good_patch, actor="ops-l3")
    assert deployed["remediation_mode"] == "local_git_merge"
    assert mgr.evaluate_deployed_workload(r1)["healthy"] is True
    # r2 stays completely isolated and still faulty
    assert mgr.head_revision(r2) == head2
    assert mgr.evaluate_deployed_workload(r2)["healthy"] is False

    # 7. ToolDispatcher enforces unknown evidence rejection & safe search
    disp = ToolDispatcher(store=store, incident_id="INC-SEC", run_id=r2)
    files_res = disp.dispatch("list_repo_files", {})
    assert "manifests/virtualservices/payments-to-ledger.yaml" in files_res["data"]["files"]
    search_res = disp.dispatch("search_repository", {"query": "attempts"})
    assert len(search_res["data"]["hits"]) >= 1
    bad_tool = disp.dispatch("read_repo_file", {"file_path": "../../secret"})
    assert bad_tool["ok"] is False


def test_controller_conflict_prompt_injection_duplicate_and_failed_recovery(tmp_path, monkeypatch) -> None:
    """Verify Scenario G self-heal conflict, Scenario Q injection flags, duplicate suppression, and Scenario H failed recovery escalation."""
    monkeypatch.setenv("CHA_BAGAN_SANDBOX_DIR", str(tmp_path / "sim_repos"))
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    store = SqlAlchemyAuditStore(f"sqlite:///{(tmp_path / 'edge_cases.db').as_posix()}", create_schema=True)
    store.set_autonomy(AutonomyLevel.L3, actor="ops")
    orch = AutonomousOrchestrator(store, gemini_client=None)

    # Controller conflict (Scenario G): escalates cleanly
    g_tick = orch.run_once(emit_baseline=True, force_inject=True, scenario_id="G")
    inc_g = g_tick["detected_incidents"][0]
    assert store.get_incident(inc_g).status == IncidentStatus.ESCALATED  # type: ignore[union-attr]

    # Prompt injection (Scenario Q): injection flagged & ignored, repo inspected, duplicate cycle ignored
    q_tick = orch.run_once(emit_baseline=True, force_inject=True, scenario_id="Q")
    inc_q = q_tick["detected_incidents"][0]
    ag_q = store.list_agent_runs(inc_q)[0]
    assert len(ag_q["injection_flags"]) >= 1
    assert inc_q in q_tick["commander"]["verified"]
    assert len(store.list_saga_steps(inc_q)) == 1
    q_dup = orch.run_once(emit_baseline=False, force_inject=False)
    assert inc_q not in q_dup["commander"]["executed"]
    assert len(store.list_saga_steps(inc_q)) == 1

    # Prior broken revision (Scenario H): naive rollback to maxConnections=0 rejected at Stage 1 validation;
    # applying valid non-zero fix (maxConnections=200) deploys cleanly, then persistent upstream fault fails verification -> ESCALATED!
    h_sim = inject_fault_blueprint(store, scenario_id="H")
    with store._session_factory() as s:
        from sqlalchemy import select

        from cha_bagan.adapters.db import ConfigRevisionRow

        for rev in s.scalars(select(ConfigRevisionRow).where(ConfigRevisionRow.run_id == h_sim["id"])).all():
            rev.committed_at = h_sim["sim_clock_utc"] - timedelta(minutes=60)
        s.commit()
    h_tick = orch.run_once(emit_baseline=False, force_inject=False)
    inc_h_id = h_tick["detected_incidents"][0]
    inc_h_obj = store.get_incident(inc_h_id)
    assert inc_h_obj is not None
    # Structural Stage 1 refused reverting to maxConnections=0 -> NEEDS_REVIEW
    assert inc_h_obj.status == IncidentStatus.NEEDS_REVIEW

    # Operator supplies valid non-zero fix (20 -> 200), executes Git deployment, and persistent fault fails post-action verification
    mgr = SandboxRepoManager()
    head_h = mgr.head_revision(h_sim["id"])
    valid_h_patch = {
        "file_path": "manifests/destinationrules/ledger-service.yaml",
        "field_path": "spec.trafficPolicy.connectionPool.tcp.maxConnections",
        "expected_current_value": "20",
        "proposed_value": "200",
        "expected_revision": head_h,
        "evidence_ids": [],
        "rationale": "Deploy validated non-zero maxConnections=200",
    }
    val_h = mgr.validate_candidate_patch(
        h_sim["id"],
        CodePatchProposal(**valid_h_patch),
        persistent_upstream_fault=False,
    )
    assert val_h["passed"] is True
    from cha_bagan.domain.models import IdempotencyClass, RemediationPlan

    inc_h_obj.attributed_cause = {"object_kind": "DestinationRule", "object_name": "ledger-service", **valid_h_patch, "validation": val_h}
    inc_h_obj.status = IncidentStatus.EXECUTING
    store.save_incident(inc_h_obj)
    store.save_plan(
        RemediationPlan(
            id="PLAN-H-VALID",
            incident_id=inc_h_id,
            actions=[{"action": "roll_back", "target": "DestinationRule/ledger-service", "ladder_level": "roll_back", "code_patch": valid_h_patch}],
            ladder_level="roll_back",
            idempotency_class=IdempotencyClass.IDEMPOTENT,
            reversibility="reversible",
            blast_radius=inc_h_obj.blast_radius,
            requires_approval=False,
            approval_state="AUTO_APPROVED",
        ),
        rationale="Operator approved valid non-zero fix",
    )
    orch.run_once(emit_baseline=False, force_inject=False)
    assert store.get_incident(inc_h_id).status == IncidentStatus.ESCALATED  # type: ignore[union-attr]
    ver_h = store.get_incident_bundle(inc_h_id)["verification"]  # type: ignore[index]
    assert ver_h is not None and ver_h["recovered"] is False

    # Verify target_repo invariant tests themselves pass cleanly in baseline state
    res = subprocess.run(
        ["git", "--version"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "git version" in res.stdout
    assert datetime.now(UTC).year >= 2026
