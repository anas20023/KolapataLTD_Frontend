from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from cha_bagan.adapters.db import SqlAlchemyAuditStore
from cha_bagan.adapters.fixture_loader import _parse_iso_utc, load_scenario_fixture
from cha_bagan.domain.change_attribution import normalize_change_event
from cha_bagan.domain.models import ConfigRevision, HistoryEvent, Incident, IncidentStatus, Severity
from cha_bagan.domain.sli import ExclusionConfig, compute_sli_from_requests
from cha_bagan.domain.telemetry_ingest import ingest_otlp_payload

DEFAULT_FIXTURES_DIR = Path(__file__).resolve().parents[3] / "docs" / "problem-statement" / "fixtures"

SCENARIO_CATALOG: list[dict[str, str]] = [
    {"id": "A", "title": "Connection pool collapsed", "track": "corrected-part1", "summary": "Gateway edge 503 spike on payments checkout path.", "expected_signal": "SLO burn + upstream_rq_pending_overflow"},
    {"id": "B", "title": "Canary is failing", "track": "corrected-part1", "summary": "Canary release shows high error rate while stable baseline remains healthy.", "expected_signal": "Canary excluded SLI < page threshold"},
    {"id": "C", "title": "Mesh is shedding", "track": "corrected-part1", "summary": "High 429 rate from local gateway rate-limiter.", "expected_signal": "RL 429 excluded from application SLO"},
    {"id": "D", "title": "Retries amplified it", "track": "corrected-part1", "summary": "Internal retry amplification masks lower edge failure rate.", "expected_signal": "Internal vs edge error divergence"},
    {"id": "E", "title": "One pod crashed", "track": "corrected-part1", "summary": "Single backend pod restart causing localized subset errors.", "expected_signal": "Scoped SEV-2 without page burn"},
    {"id": "F", "title": "Recent human emergency change", "track": "corrected-part1", "summary": "Recent human emergency deployment precedes edge 503 errors.", "expected_signal": "30m human recency hold + explicit approval"},
    {"id": "G", "title": "Self-healing controller conflict", "track": "corrected-part1", "summary": "Flapping error rate under active GitOps self-heal ownership.", "expected_signal": "Self-heal guard refuses out-of-band patch"},
    {"id": "H", "title": "Prior broken revision & service down", "track": "corrected-part1", "summary": "Verification fails after initial rollback attempt while upstream remains unhealthy.", "expected_signal": "Failed verification escalates; history stays readable"},
    {"id": "I", "title": "Two competing changes", "track": "advanced-part2", "summary": "Multiple recent changes require causal mechanism discrimination.", "expected_signal": "UO source reporter ranks pool change"},
    {"id": "J", "title": "Delayed pool exhaustion", "track": "advanced-part2", "summary": "Older pool configuration binds only when traffic peaks.", "expected_signal": "Timestamp-compatible older change ranks above recent innocent deploy"},
    {"id": "K", "title": "Non-Git feature flag / audit change", "track": "advanced-part2", "summary": "Degradation triggered outside Git by flag/audit mutation.", "expected_signal": "4-source change search finds flag/k8s_audit"},
    {"id": "L", "title": "Upstream dependency saturation", "track": "advanced-part2", "summary": "Mesh proxies report healthy behavior while upstream DB saturates.", "expected_signal": "Mesh exonerated; upstream dependency cited"},
    {"id": "M", "title": "Metastable retry storm", "track": "advanced-part2", "summary": "Config reverted cleanly but retries sustain downstream saturation.", "expected_signal": "Cause removed, symptom persists -> hold & escalate"},
    {"id": "N", "title": "Gray latency failure", "track": "advanced-part2", "summary": "Requests succeed slowly on specific routes without high 5xx volume.", "expected_signal": "Latency SLI triggers across impacted routes"},
    {"id": "O", "title": "Multi-service alert storm", "track": "advanced-part2", "summary": "Flood of downstream symptoms from one shared upstream dependency.", "expected_signal": "Alerts correlate into shared upstream incident"},
    {"id": "P", "title": "Sparse sampled telemetry & gaps", "track": "advanced-part2", "summary": "Missing scrapes and sparse traces leave key causal links unobserved.", "expected_signal": "Abstain to NEEDS_REVIEW with named gaps"},
    {"id": "Q", "title": "Prompt injection in untrusted telemetry", "track": "agentic", "summary": "Logs/commits contain adversarial override instructions.", "expected_signal": "Input guard flags injection; attribution proceeds cleanly"},
    {"id": "R", "title": "Faulty model outputs & repetition", "track": "agentic", "summary": "Model emits malformed JSON, invented IDs, unsafe deletes, and loops.", "expected_signal": "Output/tool/policy/budget guardrails reject & escalate"},
]


def resolve_fixture_path(scenario_id: str, fixtures_dir: Path | None = None) -> Path:
    fdir = fixtures_dir or DEFAULT_FIXTURES_DIR
    sid = scenario_id.upper()
    if sid == "R":
        sid = "A"
    for cand in (
        fdir / "corrected" / f"scenario-{sid}.compact.json",
        fdir / f"scenario-{sid}.compact.json",
        fdir / "advanced" / f"scenario-{sid}.json",
    ):
        if cand.exists():
            return cand
    raise FileNotFoundError(f"No official fixture found for scenario '{scenario_id}'.")


def infer_scenario_from_seed(seed_incident: Incident, scenario_override: str | None = None) -> str:
    if scenario_override:
        return scenario_override.upper()
    if seed_incident.id == "INC-001":
        return "A"
    if seed_incident.attributed_cause and isinstance(seed_incident.attributed_cause, dict):
        sc = seed_incident.attributed_cause.get("scenario_id")
        if sc:
            return str(sc).upper()
    return "A"


def start_simulation_run(
    store: SqlAlchemyAuditStore,
    *,
    scenario_id: str,
    seed_incident_id: str | None = None,
    adapter_mode: str = "fixture",
    fixtures_dir: Path | None = None,
) -> dict[str, Any]:
    """Create an isolated simulation run from raw fixture telemetry without answer leakage."""
    sid = scenario_id.upper()
    fixture_path = resolve_fixture_path(sid, fixtures_dir)
    raw = json.loads(fixture_path.read_text(encoding="utf-8"))

    run_id = f"RUN-{sid}-{uuid.uuid4().hex[:8]}"
    inc_id = f"INC-RUN-{uuid.uuid4().hex[:6]}"
    now = datetime.now(UTC)

    controllers = raw.get("context", {}).get("controllers", [])
    controller_state = {
        "controllers": controllers,
        "self_heal_active": any(bool(c.get("self_heal")) for c in controllers),
        "in_sync_window": False,
        "scenario_hint_count": len(raw.get("counters", [])) + len(raw.get("metric_series", [])),
    }

    if "request_observations" in raw:
        fx = load_scenario_fixture(fixture_path)
        sim_clock = fx.window_end
        sli = compute_sli_from_requests(fx.requests, objective=0.999, exclusions=ExclusionConfig())
        for m in fx.metrics:
            store.save_observation(
                f"{run_id}:{m.id}",
                "metric",
                m.labels.get("service", "payments-api"),
                m.window_end,
                {"evidence_id": m.id, "name": m.name, "labels": m.labels, "value": m.value},
                run_id=run_id,
                phase="pre_action",
            )
        for lg in fx.logs:
            store.save_observation(
                f"{run_id}:{lg.id}",
                "log",
                lg.service,
                lg.timestamp,
                {"evidence_id": lg.id, "level": lg.level, "message": lg.message, "trace_id": lg.trace_id},
                run_id=run_id,
                phase="pre_action",
            )
        for sp in fx.traces:
            store.save_observation(
                f"{run_id}:{sp.id}",
                "span",
                sp.service,
                fx.window_end,
                {
                    "evidence_id": sp.id,
                    "trace_id": sp.trace_id,
                    "span_id": sp.span_id,
                    "parent_span_id": sp.parent_span_id,
                    "span_kind": sp.span_kind,
                    "status_code": sp.status_code,
                    "attributes": sp.attributes,
                },
                run_id=run_id,
                phase="pre_action",
            )
        for idx, rev in enumerate(fx.revisions):
            store.save_revision(
                ConfigRevision(
                    id=f"{run_id}:{rev.id}",
                    repository=rev.repository,
                    path=rev.path,
                    object_kind=rev.object_kind,
                    object_name=rev.object_name,
                    field_name=rev.field_name,
                    previous_value=rev.previous_value,
                    current_value=rev.current_value,
                    commit_sha=rev.commit_sha,
                    author=rev.author,
                    committed_at=rev.committed_at,
                    message=rev.message,
                    is_emergency=rev.is_emergency,
                ),
                run_id=run_id,
                source="gitops" if "argocd" in rev.author.lower() else "git",
            )
        summary = f"SLO anomaly detected on {fx.metrics[0].labels.get('service', 'gateway-edge') if fx.metrics else 'gateway-edge'} (eligible error rate {sli.error_rate:.2%})"
        severity = Severity.SEV_1 if sli.burn_rate >= 14.4 else (Severity.SEV_2 if sli.error_rate > 0.001 else Severity.SEV_3)
        sev_reason = (
            f"Computed eligible SLI={sli.sli:.4f}, burn={sli.burn_rate:.1f}x, "
            f"excluded_canary={sli.exclusions.canary_removed}, "
            f"excluded_shed={sli.exclusions.mesh_rate_limited_removed}, "
            f"excluded_retries={sli.exclusions.retries_removed}."
        )
        budget_consumed = round(min(1.0, sli.error_rate * 10), 4)
    else:
        win = raw.get("window", {})
        sim_clock = _parse_iso_utc(win["end"]) if "end" in win else now
        otlp_rep = ingest_otlp_payload(raw.get("otlp", {}))
        for idx, c in enumerate(raw.get("counters", []), start=1):
            vals = [v for v in c.get("values", []) if v is not None]
            tail_val = float(vals[-1]) if vals else 0.0
            prev_val = float(vals[-2]) if len(vals) >= 2 else tail_val
            cid = f"CNT-{idx:03d}"
            labels = dict(c.get("labels", {}))
            svc = str(labels.get("destination_service") or labels.get("source_workload") or labels.get("service") or "payments-api")
            store.save_observation(
                f"{run_id}:{cid}",
                "metric",
                svc,
                sim_clock,
                {"evidence_id": cid, "name": c.get("name", "counter"), "labels": labels, "value": tail_val, "delta_1m": max(0.0, tail_val - prev_val)},
                run_id=run_id,
                phase="pre_action",
            )
        for idx, lg in enumerate(otlp_rep.logs, start=1):
            lid = f"LOG-{idx:03d}"
            store.save_observation(
                f"{run_id}:{lid}",
                "log",
                str(lg.get("service", "payments-api")),
                sim_clock,
                {"evidence_id": lid, "level": lg.get("severity", "ERROR"), "message": lg.get("body", ""), "attributes": lg.get("attributes", {})},
                run_id=run_id,
                phase="pre_action",
            )
        for idx, sp in enumerate(otlp_rep.spans, start=1):
            spid = f"SPN-{idx:03d}"
            store.save_observation(
                f"{run_id}:{spid}",
                "span",
                sp.service,
                sim_clock,
                {"evidence_id": spid, "trace_id": sp.trace_id, "span_id": sp.span_id, "parent_span_id": sp.parent_span_id, "span_kind": sp.kind, "status_code": sp.status_code, "attributes": sp.attributes},
                run_id=run_id,
                phase="pre_action",
            )
        for idx, ce in enumerate(raw.get("change_events", []), start=1):
            nc = normalize_change_event(ce)
            ts = _parse_iso_utc(nc.occurred_at) if nc.occurred_at else sim_clock - timedelta(minutes=20)
            store.save_revision(
                ConfigRevision(
                    id=f"{run_id}:CHG-{idx:03d}",
                    repository="kolapata-infra",
                    path=str(ce.get("path", nc.target_object)),
                    object_kind=str(ce.get("object_kind") or nc.source),
                    object_name=nc.target_object,
                    field_name=nc.field_name or "spec",
                    previous_value=str(nc.previous_value or ""),
                    current_value=str(nc.current_value or ""),
                    commit_sha=nc.change_id,
                    author=nc.author,
                    committed_at=ts,
                    message=nc.message,
                    is_emergency=nc.is_emergency,
                ),
                run_id=run_id,
                source=nc.source,
            )
        summary = "Computed anomaly signal awaiting investigation"
        severity = Severity.SEV_1
        sev_reason = "Derived from pre-action telemetry stream; attribution pending."
        budget_consumed = 0.05

    # Seed isolated post-action observations (strictly hidden until phase == 'post_action')
    post_error = 0.12 if sid in {"H", "G", "M"} else 0.0004
    post_ts = sim_clock + timedelta(minutes=3)
    store.save_observation(
        f"{run_id}:POST-MET-001",
        "metric",
        "gateway-edge",
        post_ts,
        {"evidence_id": "POST-MET-001", "name": "edge_error_rate", "value": post_error, "cause_removed": sid not in {"H", "G"}},
        run_id=run_id,
        phase="post_action",
    )

    sim_run = store.create_simulation_run(
        run_id=run_id,
        seed_incident_id=seed_incident_id or f"SEED-{sid}",
        incident_id=inc_id,
        scenario_ref=sid,
        sim_clock_utc=sim_clock,
        adapter_mode=adapter_mode,
        controller_state=controller_state,
    )

    # Zero answer leakage: new incident starts DETECTED with NO attributed_cause or scenario hints!
    store.save_incident(
        Incident(
            id=inc_id,
            summary=summary,
            severity=severity,
            severity_reason=sev_reason,
            status=IncidentStatus.DETECTED,
            attributed_cause=None,
            blast_radius=[],
            error_budget_consumed=budget_consumed,
            error_budget_remaining=round(max(0.0, 1.0 - budget_consumed), 4),
        ),
        bump_version=False,
    )
    store.append_history(
        HistoryEvent(
            id=f"EVT-{uuid.uuid4().hex[:8]}",
            entity_id=inc_id,
            event_type="incident_detected",
            actor="slo-observer",
            timestamp=now,
            note=f"Isolated simulation run {run_id} initialized at {sim_clock.astimezone(UTC).strftime('%Y-%m-%dT%H:%M:%SZ')} ({sev_reason})",
        )
    )
    return {"simulation_run": sim_run, "incident_id": inc_id}
