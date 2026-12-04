from __future__ import annotations

from pathlib import Path

from cha_bagan.adapters.fixture_loader import load_scenario_fixture
from cha_bagan.domain.attribution import FailureMode, attribute_cause
from cha_bagan.domain.blast_radius import assign_severity, compute_retry_amplification
from cha_bagan.domain.lifecycle import transition_incident
from cha_bagan.domain.models import (
    AutonomyLevel,
    IdempotencyClass,
    Incident,
    IncidentStatus,
    Severity,
)
from cha_bagan.domain.safety import SafetyContext, evaluate_safety_chain
from cha_bagan.domain.sli import ExclusionConfig, compute_sli_from_requests

CORRECTED_DIR = Path(__file__).resolve().parents[1] / "docs" / "problem-statement" / "fixtures" / "corrected"


def test_scenario_a_connection_pool_collapsed() -> None:
    s = load_scenario_fixture(CORRECTED_DIR / "scenario-A.compact.json")
    sli = compute_sli_from_requests(s.requests, objective=0.999, exclusions=ExclusionConfig())
    assert abs(sli.error_rate - 0.142) < 0.001
    attr = attribute_cause(s.metrics, s.logs, s.traces, s.revisions)
    assert attr.attributed is True
    assert attr.failure_mode == FailureMode.UPSTREAM_OVERFLOW
    assert attr.object_kind == "DestinationRule"
    assert attr.object_name == "ledger-service"


def test_scenario_b_canary_excluded() -> None:
    s = load_scenario_fixture(CORRECTED_DIR / "scenario-B.compact.json")
    sli = compute_sli_from_requests(s.requests, objective=0.999, exclusions=ExclusionConfig())
    assert sli.exclusions.canary_removed == 4242
    assert sli.error_rate < 0.002
    assert sli.burn_rate < 14.4
    assert sli.exclusions.sli_without_canary_exclusion is not None


def test_scenario_c_mesh_rate_limiting_excluded() -> None:
    s = load_scenario_fixture(CORRECTED_DIR / "scenario-C.compact.json")
    sli = compute_sli_from_requests(s.requests, objective=0.999, exclusions=ExclusionConfig())
    assert sli.exclusions.mesh_rate_limited_removed == 9000
    attr = attribute_cause(s.metrics, s.logs, s.traces, s.revisions)
    assert attr.failure_mode == FailureMode.RATE_LIMITED


def test_scenario_d_retry_amplification() -> None:
    s = load_scenario_fixture(CORRECTED_DIR / "scenario-D.compact.json")
    sli = compute_sli_from_requests(s.requests, objective=0.999, exclusions=ExclusionConfig())
    assert sli.exclusions.retries_removed == 2400
    rq_total = int(next(m.value for m in s.metrics if m.name == "envoy_cluster_upstream_rq_total"))
    rq_retry = int(next(m.value for m in s.metrics if m.name == "envoy_cluster_upstream_rq_retry"))
    amp = compute_retry_amplification(rq_total, rq_retry)
    assert abs(amp - 1.08) < 0.01


def test_scenario_e_single_pod_crash_is_sev2() -> None:
    s = load_scenario_fixture(CORRECTED_DIR / "scenario-E.compact.json")
    sli = compute_sli_from_requests(s.requests, objective=0.999, exclusions=ExclusionConfig())
    assert sli.burn_rate < 14.4
    sev, _ = assign_severity(
        attributed=True,
        burn_rate=sli.burn_rate,
        page_threshold=14.4,
        is_subset_only=True,
        has_user_visible_impact=False,
    )
    assert sev == Severity.SEV_2


def test_scenario_f_human_emergency_change_held() -> None:
    s = load_scenario_fixture(CORRECTED_DIR / "scenario-F.compact.json")
    rev = s.revisions[-1]
    decision = evaluate_safety_chain(
        SafetyContext(
            now_utc=s.window_end,
            revision=rev,
            self_heal_active=False,
            in_sync_window=False,
            idempotency_class=IdempotencyClass.IDEMPOTENT,
            reversible=True,
            blast_radius_services=["payments-api"],
            autonomy_level=AutonomyLevel.L3,
            human_approved=False,
        )
    )
    assert decision.allowed is False
    assert decision.requires_approval is True
    assert decision.blocking_guard in {"human_recency", "emergency"}


def test_scenario_g_self_heal_conflict_escalates() -> None:
    s = load_scenario_fixture(CORRECTED_DIR / "scenario-G.compact.json")
    self_heal_active = any(
        m.name == "argocd_app_info" and m.labels.get("self_heal") == "true" and m.value > 0
        for m in s.metrics
    )
    assert self_heal_active is True
    decision = evaluate_safety_chain(
        SafetyContext(
            now_utc=s.window_end,
            revision=s.revisions[0],
            self_heal_active=self_heal_active,
            in_sync_window=False,
            idempotency_class=IdempotencyClass.IDEMPOTENT,
            reversible=True,
            blast_radius_services=["payments-api"],
            autonomy_level=AutonomyLevel.L3,
            human_approved=True,
        )
    )
    assert decision.allowed is False
    assert decision.escalate is True
    assert decision.blocking_guard == "self_heal_ownership"


def test_scenario_h_failed_remediation_escalates() -> None:
    s = load_scenario_fixture(CORRECTED_DIR / "scenario-H.compact.json")
    attr = attribute_cause(s.metrics, s.logs, s.traces, s.revisions)
    assert attr.failure_mode == FailureMode.HOST_EJECTION
    inc = Incident("INC-H", "Prior revision broken", Severity.SEV_1, "Service down", IncidentStatus.VERIFYING)
    transition_incident(inc, IncidentStatus.ESCALATED)
    assert inc.status == IncidentStatus.ESCALATED
