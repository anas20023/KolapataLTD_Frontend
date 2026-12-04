from __future__ import annotations

import json
from pathlib import Path

from cha_bagan.domain.attribution import FailureMode
from cha_bagan.domain.change_attribution import attribute_by_mechanism
from cha_bagan.domain.correlate import correlate_evidence
from cha_bagan.domain.telemetry_ingest import ingest_otlp_payload

ADV_DIR = Path(__file__).resolve().parents[1] / "docs" / "problem-statement" / "fixtures" / "advanced"
OFF_PATH = {"fx-rates-cache", "settlement-service", "notification-service"}


def _load(rel: str) -> dict:
    return json.loads((ADV_DIR / rel).read_text(encoding="utf-8"))


def test_r9_correlation_and_r10_scenario_i_two_changes() -> None:
    d = _load("scenario-I.json")
    ing = ingest_otlp_payload(d["otlp"])
    corr = correlate_evidence(spans=ing.spans, logs=ing.logs)
    assert len(corr.joined_traces) > 0
    assert len(corr.queries) == 2

    res = attribute_by_mechanism(
        raw_changes=d["change_events"],
        affected_services=["payments-api", "ledger-service"],
        off_path_services=OFF_PATH,
        failure_mode=FailureMode.UPSTREAM_OVERFLOW,
        has_traces=bool(ing.spans),
        has_metrics=True,
    )
    assert res.attributed is True
    assert "ledger-service" in res.ranked_candidates[0].change.target_object
    assert any("fx-rates-cache" in r for r in res.ruled_out)


def test_r10_scenario_k_change_outside_git() -> None:
    d = _load("scenario-K.json")
    ing = ingest_otlp_payload(d["otlp"])
    res = attribute_by_mechanism(
        raw_changes=d["change_events"],
        affected_services=["ledger-service", "payments-api"],
        off_path_services=OFF_PATH,
        failure_mode=FailureMode.GENUINE_UPSTREAM_ERROR,
        has_traces=bool(ing.spans),
        has_metrics=True,
    )
    assert set(res.sources_searched) >= {"git", "gitops", "k8s_audit", "feature_flag"}
    assert res.attributed is True
    assert res.ranked_candidates[0].change.source in {"feature_flag", "k8s_audit"}


def test_r10_scenario_l_mesh_exonerated() -> None:
    d = _load("scenario-L.json")
    ing = ingest_otlp_payload(d["otlp"])
    res = attribute_by_mechanism(
        raw_changes=d["change_events"],
        affected_services=["ledger-service", "payments-api"],
        off_path_services=OFF_PATH,
        failure_mode=FailureMode.GENUINE_UPSTREAM_ERROR,
        has_traces=bool(ing.spans),
        has_metrics=True,
    )
    assert res.attributed is True
    assert res.mesh_exonerated is True


def test_r10_scenario_p_blind_spot_abstains() -> None:
    d = _load("scenario-P.json")
    ing = ingest_otlp_payload(d["otlp"])
    res = attribute_by_mechanism(
        raw_changes=d["change_events"],
        affected_services=["ledger-service", "payments-api"],
        off_path_services=OFF_PATH,
        failure_mode=FailureMode.UPSTREAM_OVERFLOW,
        has_traces=bool(ing.spans),
        has_metrics=True,
    )
    assert res.attributed is False
    assert "trace_spans" in res.missing_evidence
    assert "git_history_rewritten" in res.missing_evidence


def test_r10_variants_http2_and_authorship_ambiguity() -> None:
    h2 = _load("variants/http2.json")
    res_h2 = attribute_by_mechanism(
        raw_changes=h2["change_events"],
        affected_services=["ledger-service"],
        off_path_services=OFF_PATH,
        failure_mode=FailureMode.UPSTREAM_OVERFLOW,
        has_traces=True,
        has_metrics=True,
        protocol="HTTP/2",
    )
    assert res_h2.attributed is True
    assert "http2MaxRequests" in (res_h2.ranked_candidates[0].change.field_name or "")

    aa = _load("variants/authorship-ambiguity.json")
    res_aa = attribute_by_mechanism(
        raw_changes=aa["change_events"],
        affected_services=["ledger-service"],
        off_path_services=OFF_PATH,
        failure_mode=FailureMode.UPSTREAM_OVERFLOW,
        has_traces=True,
        has_metrics=True,
    )
    assert res_aa.attributed is True
    assert res_aa.ranked_candidates[0].change.source == "k8s_audit"
    assert res_aa.ranked_candidates[0].change.author == "nadia.islam@kolapata.example"
