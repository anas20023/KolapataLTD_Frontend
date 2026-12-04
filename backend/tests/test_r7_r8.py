from __future__ import annotations

import json
from pathlib import Path

from cha_bagan.domain.sli import BurnRateTier
from cha_bagan.domain.slo_72h import (
    compute_latency_sli,
    compute_occurrences_vs_timeslices,
    counter_deltas_with_resets,
    evaluate_72h_windows,
    export_openslo_dict,
)
from cha_bagan.domain.telemetry_ingest import ingest_otlp_payload, normalize_semconv_attributes

ADV_DIR = Path(__file__).resolve().parents[1] / "docs" / "problem-statement" / "fixtures" / "advanced"


def test_r8_counter_reset_scrape_gap_and_latency_sli() -> None:
    d = json.loads((ADV_DIR / "variants" / "latency-queueing.json").read_text(encoding="utf-8"))
    counters = d["counters"]

    pod_200 = next(c for c in counters if c["labels"].get("pod") == "payments-api-7d9f8c6b5-x4k2p")
    pod_analysis = counter_deltas_with_resets(pod_200["values"])
    assert 3420 in pod_analysis.reset_indices
    assert 3920 in pod_analysis.gap_indices and 3921 in pod_analysis.gap_indices

    good_200 = next(
        c for c in counters if c["name"] == "istio_requests_total" and c["labels"].get("response_code") == "200" and "route" not in c["labels"] and "pod" not in c["labels"]
    )
    bad_503 = next(
        c for c in counters if c["name"] == "istio_requests_total" and c["labels"].get("response_code") == "503" and c["labels"].get("response_flags") == "UO"
    )
    good_d = counter_deltas_with_resets(good_200["values"]).deltas
    bad_d = counter_deltas_with_resets(bad_503["values"]).deltas

    ladder = [
        BurnRateTier(1, 60, 5, 14.4),
        BurnRateTier(2, 360, 30, 6.0),
        BurnRateTier(3, 1440, 120, 3.0),
        BurnRateTier(4, 4320, 360, 1.0),
    ]
    evals = evaluate_72h_windows(good_deltas=good_d, bad_deltas=bad_d, objective=0.999, ladder=ladder)
    assert len(evals) == 4
    assert any(e.firing for e in evals)

    occ, tsl = compute_occurrences_vs_timeslices(good_d, bad_d)
    assert occ is not None and tsl is not None

    # Low-traffic guard on /v1/payments/payout
    payout_200 = next(c for c in counters if c["labels"].get("route") == "/v1/payments/payout" and c["labels"].get("response_code") == "200")
    payout_503 = next(c for c in counters if c["labels"].get("route") == "/v1/payments/payout" and c["labels"].get("response_code") == "503")
    payout_evals = evaluate_72h_windows(
        good_deltas=counter_deltas_with_resets(payout_200["values"]).deltas,
        bad_deltas=counter_deltas_with_resets(payout_503["values"]).deltas,
        objective=0.999,
        ladder=[BurnRateTier(1, 60, 5, 14.4)],
        min_requests_per_window=5000,
    )
    assert payout_evals[0].low_traffic is True and payout_evals[0].firing is False

    # Latency SLI on le=300
    le_300 = next(c for c in counters if c["name"] == "istio_request_duration_milliseconds_bucket" and c["labels"].get("le") == "300")
    tot_lat = next(c for c in counters if c["name"] == "istio_request_duration_milliseconds_count")
    lat_sli = compute_latency_sli(
        counter_deltas_with_resets(le_300["values"]).deltas[-30:],
        counter_deltas_with_resets(tot_lat["values"]).deltas[-30:],
    )
    assert lat_sli is not None and lat_sli < 0.99

    openslo = export_openslo_dict("payments-api", 0.999)
    assert openslo["kind"] == "SLO"


def test_r7_otlp_semconv_dedup_and_collector_degraded() -> None:
    assert normalize_semconv_attributes({"http.status_code": 503})["http.response.status_code"] == 503

    d = json.loads((ADV_DIR / "scenario-I.json").read_text(encoding="utf-8"))
    seen: set[tuple[str, str]] = set()
    first = ingest_otlp_payload(d["otlp"], collector_up=True, seen_span_keys=seen)
    assert len(first.spans) > 0
    assert len(first.logs) > 0
    assert first.degraded_mode is False

    replay = ingest_otlp_payload(d["otlp"], collector_up=False, seen_span_keys=seen)
    assert replay.degraded_mode is True
    assert replay.duplicates_suppressed == len(first.spans)
    assert "collector_outage_degraded" in replay.pipeline_faults
