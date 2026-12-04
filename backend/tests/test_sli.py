from __future__ import annotations

from datetime import datetime, timezone

from cha_bagan.domain.models import RequestObservation
from cha_bagan.domain.sli import (
    BurnRateTier,
    ExclusionConfig,
    compute_sli_from_requests,
    compute_sli_from_series,
    evaluate_burn_rate_ladder,
)


def _req(
    idx: int,
    outcome: str = "success",
    attempt: int = 1,
    is_canary: bool = False,
    mesh_rejected: bool = False,
) -> RequestObservation:
    return RequestObservation(
        id=f"REQ-{idx:05d}",
        timestamp=datetime(2026, 12, 3, 2, 0, 0, tzinfo=timezone.utc),
        route="/v1/payments/charge",
        service="payments-api",
        outcome=outcome,
        attempt_number=attempt,
        is_canary=is_canary,
        mesh_rejected=mesh_rejected,
        latency_ms=50.0,
    )


def test_sli_from_requests_applies_all_three_exclusions() -> None:
    rows = (
        [_req(i, "success") for i in range(1, 90)]
        + [_req(90, "error")]
        + [_req(i, "error", is_canary=True) for i in range(91, 96)]
        + [_req(i, "error", mesh_rejected=True) for i in range(96, 99)]
        + [_req(i, "error", attempt=2) for i in range(99, 101)]
    )
    res = compute_sli_from_requests(rows, objective=0.999, exclusions=ExclusionConfig())
    assert res.total_raw == 100
    assert res.total_included == 90
    assert res.failed_included == 1
    assert res.exclusions.canary_removed == 5
    assert res.exclusions.mesh_rate_limited_removed == 3
    assert res.exclusions.retries_removed == 2
    assert res.exclusions.sli_without_canary_exclusion is not None


def test_sli_from_series_matches_objective_change() -> None:
    res_999 = compute_sli_from_series(
        total_requests=30000,
        error_requests=4260,
        canary_total=4242,
        canary_errors=4242,
        rate_limited_errors=0,
        retry_total=0,
        retry_errors=0,
        objective=0.999,
        exclusions=ExclusionConfig(),
    )
    res_99 = compute_sli_from_series(
        total_requests=30000,
        error_requests=4260,
        canary_total=4242,
        canary_errors=4242,
        rate_limited_errors=0,
        retry_total=0,
        retry_errors=0,
        objective=0.99,
        exclusions=ExclusionConfig(),
    )
    assert abs(res_999.burn_rate - res_99.burn_rate * 10) < 1e-6


def test_burn_rate_ladder_requires_both_windows() -> None:
    ladder = [BurnRateTier(tier=1, long_window_minutes=60, short_window_minutes=5, threshold=14.4)]
    assert evaluate_burn_rate_ladder(11.8, 142.0, ladder) == []
    assert evaluate_burn_rate_ladder(15.0, 142.0, ladder) == ladder
