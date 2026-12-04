from __future__ import annotations

from pathlib import Path

from cha_bagan.adapters.fixture_loader import load_scenario_fixture
from cha_bagan.domain.sli import ExclusionConfig, compute_sli_from_requests

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "docs" / "problem-statement" / "fixtures"


def test_load_scenario_a_compact_fixture() -> None:
    path = FIXTURES_DIR / "scenario-A.compact.json"
    scenario = load_scenario_fixture(path)
    assert len(scenario.requests) == 30000
    assert scenario.requests[0].id == "REQ-00001"
    sli = compute_sli_from_requests(scenario.requests, objective=0.999, exclusions=ExclusionConfig())
    assert abs(sli.error_rate - 0.142) < 0.001
    assert abs(sli.burn_rate - 142.0) < 1.0
