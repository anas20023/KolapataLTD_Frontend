from __future__ import annotations

from dataclasses import dataclass

from cha_bagan.domain.models import Severity


@dataclass(frozen=True)
class BlastRadiusResult:
    affected_services: list[str]
    affected_routes: list[str]
    user_visible_requests: int
    user_visible_error_rate: float
    internal_error_rate: float
    retry_amplification_factor: float


def compute_retry_amplification(
    upstream_rq_total: int,
    upstream_rq_retry: int,
) -> float:
    """Compute load amplification factor: total / (total - retry) per Part II errata."""
    base = upstream_rq_total - upstream_rq_retry
    if base <= 0:
        return 1.0
    return upstream_rq_total / base


def assign_severity(
    *,
    attributed: bool,
    burn_rate: float,
    page_threshold: float,
    is_subset_only: bool,
    has_user_visible_impact: bool,
) -> tuple[Severity, str]:
    """Assign severity from measured impact and burn rate, never from report count alone."""
    if not attributed:
        return Severity.UNATTRIBUTED, "Evidence does not support a specific cause."
    if burn_rate >= page_threshold and not is_subset_only:
        return Severity.SEV_1, f"User-visible burn rate {burn_rate:.1f}x >= {page_threshold:.1f}x page threshold."
    if is_subset_only or has_user_visible_impact:
        return Severity.SEV_2, "Degradation confined to a subset (pod, canary, route, or internal dependency)."
    return Severity.SEV_3, "Configuration or health anomaly with no measured user-visible impact."
