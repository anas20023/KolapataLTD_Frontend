from __future__ import annotations

from dataclasses import dataclass

from cha_bagan.domain.sli import BurnRateTier


@dataclass(frozen=True)
class CounterSeriesAnalysis:
    deltas: list[float | None]
    reset_indices: list[int]
    gap_indices: list[int]


@dataclass(frozen=True)
class WindowBurnEvaluation:
    tier: int
    long_burn: float | None
    short_burn: float | None
    firing: bool
    no_data: bool
    low_traffic: bool


def counter_deltas_with_resets(values: list[float | None]) -> CounterSeriesAnalysis:
    """Compute 1-minute increments, handling counter resets and preserving scrape gaps (None)."""
    deltas: list[float | None] = []
    resets: list[int] = []
    gaps: list[int] = []
    prev: float | None = None

    for idx, val in enumerate(values):
        if val is None:
            deltas.append(None)
            gaps.append(idx)
            prev = None
            continue
        if prev is None:
            deltas.append(0.0 if idx == 0 else val)
        elif val < prev:
            resets.append(idx)
            deltas.append(val)
        else:
            deltas.append(val - prev)
        prev = val

    return CounterSeriesAnalysis(deltas=deltas, reset_indices=resets, gap_indices=gaps)


def _sum_window(deltas: list[float | None], minutes: int) -> tuple[float, int]:
    tail = deltas[-minutes:] if minutes < len(deltas) else deltas
    valid = [v for v in tail if v is not None]
    return sum(valid), len(valid)


def evaluate_72h_windows(
    *,
    good_deltas: list[float | None],
    bad_deltas: list[float | None],
    objective: float,
    ladder: list[BurnRateTier],
    min_requests_per_window: int = 100,
) -> list[WindowBurnEvaluation]:
    """Evaluate multi-window burn rates over 1-minute counter deltas with gap & low-traffic guards."""
    allowed_err = max(1e-9, 1.0 - objective)
    results: list[WindowBurnEvaluation] = []

    for tier in ladder:
        lg_good, lg_n = _sum_window(good_deltas, tier.long_window_minutes)
        lg_bad, _ = _sum_window(bad_deltas, tier.long_window_minutes)
        sh_good, sh_n = _sum_window(good_deltas, tier.short_window_minutes)
        sh_bad, _ = _sum_window(bad_deltas, tier.short_window_minutes)

        lg_tot = lg_good + lg_bad
        sh_tot = sh_good + sh_bad

        if lg_n == 0 or sh_n == 0 or lg_tot == 0 or sh_tot == 0:
            results.append(WindowBurnEvaluation(tier.tier, None, None, False, True, False))
            continue

        if lg_tot < min_requests_per_window or sh_tot < min_requests_per_window:
            results.append(WindowBurnEvaluation(tier.tier, None, None, False, False, True))
            continue

        lg_burn = (lg_bad / lg_tot) / allowed_err
        sh_burn = (sh_bad / sh_tot) / allowed_err
        firing = lg_burn >= tier.threshold and sh_burn >= tier.threshold
        results.append(WindowBurnEvaluation(tier.tier, lg_burn, sh_burn, firing, False, False))

    return results


def compute_occurrences_vs_timeslices(
    good_deltas: list[float | None],
    bad_deltas: list[float | None],
    slice_target: float = 0.999,
) -> tuple[float | None, float | None]:
    """Return (occurrences_sli, timeslices_sli) ignoring None gap slices."""
    total_good = 0.0
    total_all = 0.0
    good_slices = 0
    eligible_slices = 0

    for g, b in zip(good_deltas, bad_deltas):
        if g is None or b is None or (g + b) <= 0:
            continue
        total_good += g
        total_all += g + b
        eligible_slices += 1
        if (g / (g + b)) >= slice_target:
            good_slices += 1

    occ = (total_good / total_all) if total_all > 0 else None
    tsl = (good_slices / eligible_slices) if eligible_slices > 0 else None
    return occ, tsl


def compute_latency_sli(
    le_bucket_deltas: list[float | None],
    total_count_deltas: list[float | None],
) -> float | None:
    """Compute latency SLI = requests <= threshold / total requests."""
    le_sum = sum(v for v in le_bucket_deltas if v is not None)
    tot_sum = sum(v for v in total_count_deltas if v is not None)
    if tot_sum <= 0:
        return None
    return min(1.0, le_sum / tot_sum)


def export_openslo_dict(service: str, objective: float, window_days: int = 30) -> dict[str, object]:
    """Export an OpenSLO-compatible SLO specification dictionary."""
    return {
        "apiVersion": "openslo/v1",
        "kind": "SLO",
        "metadata": {"name": f"{service}-availability"},
        "spec": {
            "service": service,
            "budgetingMethod": "Occurrences",
            "timeWindow": [{"duration": f"{window_days * 24}h", "isRolling": True}],
            "objectives": [{"target": objective, "displayName": f"{objective * 100:.2f}%"}],
        },
    }
