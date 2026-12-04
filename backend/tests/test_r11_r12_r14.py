from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from cha_bagan.domain.git_saga import (
    SagaStep,
    analyze_gitops_context,
    plan_field_level_revert,
    run_git_remediation_saga,
)
from cha_bagan.domain.learning import (
    OperatorCorrection,
    compute_calibration_metrics,
    find_applicable_corrections,
    generate_post_incident_review,
)
from cha_bagan.domain.models import HistoryEvent, Incident, IncidentStatus, Severity
from cha_bagan.domain.verification import evaluate_recovery_state

ADV_DIR = Path(__file__).resolve().parents[1] / "docs" / "problem-statement" / "fixtures" / "advanced"


def _load(rel: str) -> dict:
    return json.loads((ADV_DIR / rel).read_text(encoding="utf-8"))


def test_r11_gitops_variants_and_saga_compensation() -> None:
    rc = _load("variants/gitops-revert-conflict.json")
    plan = plan_field_level_revert(
        target_object="ledger-service",
        target_field="trafficPolicy.connectionPool.tcp.maxConnections",
        desired_value="200",
        raw_changes=rc["change_events"],
    )
    assert plan.safe_field_revert is True
    assert any("http1MaxPendingRequests" in p for p in plan.preserved_emergency_fields)

    sw = _load("variants/gitops-sync-window.json")
    sw_state = analyze_gitops_context(sw["context"])
    assert sw_state.deny_sync_window_active is True

    fl = _load("variants/gitops-flux-slow.json")
    fl_state = analyze_gitops_context(fl["context"])
    assert fl_state.predicts_silent_regression is True
    assert fl_state.reconcile_interval == "10m"

    compensated: list[str] = []
    steps = [SagaStep("safety_chain"), SagaStep("open_revert_pr"), SagaStep("ci_and_approval"), SagaStep("sync_confirm")]
    res = run_git_remediation_saga(
        steps,
        execute_step=lambda s: s.name != "ci_and_approval",
        compensate_step=lambda s: compensated.append(s.name),
    )
    assert res.succeeded is False
    assert res.failed_step == "ci_and_approval"
    assert compensated == ["open_revert_pr", "safety_chain"]


def test_r12_scenario_m_metastable_retry_storm() -> None:
    m = _load("scenario-M.json")
    reverted = any(
        "Revert" in (c.get("message") or "") and c.get("current") == "200"
        for c in m["change_events"]
    )
    assert reverted is True

    assessment = evaluate_recovery_state(
        desired_live_reverted=True,
        sli_recovered=False,
        retry_ratio=0.12,
        hold_minutes_elapsed=2,
    )
    assert assessment.cause_removed is True
    assert assessment.symptom_resolved is False
    assert assessment.metastable_retry_storm is True
    assert assessment.proposed_next_step == "held_load_shedding"


def test_r14_correction_reuse_calibration_and_pir() -> None:
    corr = OperatorCorrection(
        id="COR-1",
        incident_id="INC-001",
        mechanism="UO",
        entity="ledger-service",
        original_cause="payments-api",
        corrected_cause="DestinationRule/ledger-service.maxConnections",
        actor="sre-demo",
        recorded_at=datetime(2026, 12, 3, 2, 15, 0, tzinfo=UTC),
    )
    matches = find_applicable_corrections([corr], mechanism="UO", entity="ledger-service")
    assert len(matches) == 1
    assert matches[0].corrected_cause == "DestinationRule/ledger-service.maxConnections"

    cal = compute_calibration_metrics(
        confirmed_correct=4,
        confirmed_total=5,
        abstained_correct=2,
        insufficient_total=2,
        valid_evidence_paths=8,
        checked_evidence_paths=8,
    )
    assert cal.attribution_precision == 0.8
    assert cal.correct_abstention_rate == 1.0
    assert cal.evidence_path_validity == 1.0

    inc = Incident("INC-001", "Pool collapse", Severity.SEV_1, "142x", IncidentStatus.RESOLVED, error_budget_consumed=0.0164)
    pir = generate_post_incident_review(
        incident=inc,
        history=[HistoryEvent("E1", "INC-001", "incident_resolved", "sre-demo", datetime.now(UTC), "Closed.")],
        gaps=[],
        lessons=["Require compare-and-set PR checks on DestinationRule edits."],
    )
    assert pir["incident_id"] == "INC-001"
    assert len(pir["timeline"]) == 1
