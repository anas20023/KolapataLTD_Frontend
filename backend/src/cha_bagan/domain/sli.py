from __future__ import annotations

from dataclasses import dataclass

from cha_bagan.domain.models import RequestObservation


@dataclass(frozen=True)
class ExclusionConfig:
    exclude_canary: bool = True
    exclude_mesh_rate_limited: bool = True
    exclude_retries: bool = True


@dataclass(frozen=True)
class BurnRateTier:
    tier: int
    long_window_minutes: int
    short_window_minutes: int
    threshold: float
    action: str = "page"


@dataclass(frozen=True)
class ExclusionBreakdown:
    canary_removed: int
    mesh_rate_limited_removed: int
    retries_removed: int
    sli_without_canary_exclusion: float | None
    sli_without_rate_limit_exclusion: float | None
    sli_without_retry_exclusion: float | None


@dataclass(frozen=True)
class SliResult:
    total_raw: int
    total_included: int
    failed_included: int
    sli: float
    error_rate: float
    burn_rate: float
    exclusions: ExclusionBreakdown


def _safe_sli(total: int, failed: int) -> float:
    if total <= 0:
        return 1.0
    return (total - failed) / total


def compute_sli_from_requests(
    requests: list[RequestObservation],
    objective: float,
    exclusions: ExclusionConfig,
) -> SliResult:
    """Compute user-visible SLI, exclusion counts, counterfactuals, and burn rate from request rows."""
    canary_removed = 0
    rate_limited_removed = 0
    retries_removed = 0

    included: list[RequestObservation] = []
    for req in requests:
        if exclusions.exclude_canary and req.is_canary:
            canary_removed += 1
            continue
        if exclusions.exclude_mesh_rate_limited and req.mesh_rejected:
            rate_limited_removed += 1
            continue
        if exclusions.exclude_retries and req.attempt_number > 1:
            retries_removed += 1
            continue
        included.append(req)

    total_included = len(included)
    failed_included = sum(1 for r in included if r.outcome != "success")
    sli = _safe_sli(total_included, failed_included)
    error_rate = 1.0 - sli
    allowed_error = max(1e-9, 1.0 - objective)
    burn_rate = error_rate / allowed_error

    def _counterfactual(include_canary: bool, include_rl: bool, include_retry: bool) -> float | None:
        subset = [
            r
            for r in requests
            if (include_canary or not (exclusions.exclude_canary and r.is_canary))
            and (include_rl or not (exclusions.exclude_mesh_rate_limited and r.mesh_rejected))
            and (include_retry or not (exclusions.exclude_retries and r.attempt_number > 1))
        ]
        return _safe_sli(len(subset), sum(1 for r in subset if r.outcome != "success"))

    breakdown = ExclusionBreakdown(
        canary_removed=canary_removed,
        mesh_rate_limited_removed=rate_limited_removed,
        retries_removed=retries_removed,
        sli_without_canary_exclusion=_counterfactual(True, False, False) if canary_removed else None,
        sli_without_rate_limit_exclusion=_counterfactual(False, True, False) if rate_limited_removed else None,
        sli_without_retry_exclusion=_counterfactual(False, False, True) if retries_removed else None,
    )

    return SliResult(
        total_raw=len(requests),
        total_included=total_included,
        failed_included=failed_included,
        sli=sli,
        error_rate=error_rate,
        burn_rate=burn_rate,
        exclusions=breakdown,
    )


def compute_sli_from_series(
    total_requests: int,
    error_requests: int,
    canary_total: int,
    canary_errors: int,
    rate_limited_errors: int,
    retry_total: int,
    retry_errors: int,
    objective: float,
    exclusions: ExclusionConfig,
) -> SliResult:
    """Compute user-visible SLI and burn rate from aggregated metric series counters."""
    canary_rem = canary_total if exclusions.exclude_canary else 0
    canary_err_rem = canary_errors if exclusions.exclude_canary else 0
    rl_rem = rate_limited_errors if exclusions.exclude_mesh_rate_limited else 0
    retry_rem = retry_total if exclusions.exclude_retries else 0
    retry_err_rem = retry_errors if exclusions.exclude_retries else 0

    total_included = max(0, total_requests - canary_rem - rl_rem - retry_rem)
    failed_included = max(0, error_requests - canary_err_rem - rl_rem - retry_err_rem)
    sli = _safe_sli(total_included, failed_included)
    error_rate = 1.0 - sli
    allowed_error = max(1e-9, 1.0 - objective)
    burn_rate = error_rate / allowed_error

    breakdown = ExclusionBreakdown(
        canary_removed=canary_rem,
        mesh_rate_limited_removed=rl_rem,
        retries_removed=retry_rem,
        sli_without_canary_exclusion=_safe_sli(total_included + canary_rem, failed_included + canary_err_rem)
        if canary_rem
        else None,
        sli_without_rate_limit_exclusion=_safe_sli(total_included + rl_rem, failed_included + rl_rem)
        if rl_rem
        else None,
        sli_without_retry_exclusion=_safe_sli(total_included + retry_rem, failed_included + retry_err_rem)
        if retry_rem
        else None,
    )

    return SliResult(
        total_raw=total_requests,
        total_included=total_included,
        failed_included=failed_included,
        sli=sli,
        error_rate=error_rate,
        burn_rate=burn_rate,
        exclusions=breakdown,
    )


def evaluate_burn_rate_ladder(
    long_burn_rate: float,
    short_burn_rate: float,
    ladder: list[BurnRateTier],
) -> list[BurnRateTier]:
    """Return all tiers where BOTH long and short windows exceed the tier threshold."""
    return [
        t for t in ladder if long_burn_rate >= t.threshold and short_burn_rate >= t.threshold
    ]
