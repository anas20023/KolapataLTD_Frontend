from __future__ import annotations

from cha_bagan.domain.blast_radius import assign_severity, compute_retry_amplification
from cha_bagan.domain.models import Severity


def test_retry_amplification_part2_errata() -> None:
    # 32,400 total, 2,400 retries -> 32400 / 30000 = 1.08x
    amp = compute_retry_amplification(upstream_rq_total=32400, upstream_rq_retry=2400)
    assert abs(amp - 1.08) < 1e-6


def test_single_crashed_pod_is_sev2_not_sev1() -> None:
    sev, _ = assign_severity(
        attributed=True,
        burn_rate=0.0,
        page_threshold=14.4,
        is_subset_only=True,
        has_user_visible_impact=False,
    )
    assert sev == Severity.SEV_2


def test_page_burn_rate_is_sev1() -> None:
    sev, _ = assign_severity(
        attributed=True,
        burn_rate=142.0,
        page_threshold=14.4,
        is_subset_only=False,
        has_user_visible_impact=True,
    )
    assert sev == Severity.SEV_1


def test_unattributed_is_unattributed() -> None:
    sev, _ = assign_severity(
        attributed=False,
        burn_rate=142.0,
        page_threshold=14.4,
        is_subset_only=False,
        has_user_visible_impact=True,
    )
    assert sev == Severity.UNATTRIBUTED
