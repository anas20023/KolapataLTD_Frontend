from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from cha_bagan.adapters.fixture_loader import load_scenario_fixture
from cha_bagan.domain.attribution import FailureMode, attribute_cause, classify_failure_mode
from cha_bagan.domain.models import LogLine, MetricSeries, TraceSpan

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "docs" / "problem-statement" / "fixtures"


def test_attribute_scenario_a_connection_pool_collapse() -> None:
    scenario = load_scenario_fixture(FIXTURES_DIR / "scenario-A.compact.json")
    res = attribute_cause(
        metrics=scenario.metrics,
        logs=scenario.logs,
        traces=scenario.traces,
        revisions=scenario.revisions,
    )
    assert res.attributed is True
    assert res.failure_mode == FailureMode.UPSTREAM_OVERFLOW
    assert res.object_kind == "DestinationRule"
    assert res.object_name == "ledger-service"
    assert res.previous_value == "200"
    assert res.current_value == "20"
    assert res.evidence is not None
    assert len(res.evidence.metric_ids) >= 1
    assert len(res.evidence.log_ids) >= 1
    assert len(res.evidence.trace_ids) >= 1
    assert len(res.ruled_out) >= 1


def test_classify_rate_limit_429() -> None:
    now = datetime(2026, 12, 3, 2, 0, 0, tzinfo=timezone.utc)
    metrics = [MetricSeries("M1", "envoy_http_local_rate_limited", {}, now, now, 9000.0)]
    logs = [LogLine("L1", now, "gateway-edge", "WARN", "ratelimit 429", "tr-1")]
    traces = [TraceSpan("T1", "tr-1", "s1", None, "gateway-edge", "SERVER", 429, {"response_flags": "RL"})]
    assert classify_failure_mode(metrics, logs, traces) == FailureMode.RATE_LIMITED


def test_decline_attribution_when_evidence_missing() -> None:
    res = attribute_cause(metrics=[], logs=[], traces=[], revisions=[])
    assert res.attributed is False
    assert "metric_series" in res.missing_evidence
    assert "config_revisions" in res.missing_evidence
