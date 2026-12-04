from __future__ import annotations

import random
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import select

from cha_bagan.adapters.db import (
    HistoryEventRow,
    IncidentRow,
    RemediationPlanRow,
    SqlAlchemyAuditStore,
    compute_action_digest,
    load_database_url,
)
from cha_bagan.adapters.fixture_loader import load_scenario_fixture
from cha_bagan.domain.attribution import attribute_cause
from cha_bagan.domain.blast_radius import assign_severity
from cha_bagan.domain.models import HistoryEvent, Incident, IncidentStatus, Severity
from cha_bagan.domain.sli import ExclusionConfig, compute_sli_from_requests

DEFAULT_FIXTURES_DIR = Path(__file__).resolve().parents[3] / "docs" / "problem-statement" / "fixtures"

DEMO_SCENARIO_TEMPLATES: list[dict[str, Any]] = [
    {
        "scenario": "A",
        "summary_tpl": "[Scenario A #{n}] Connection pool collapsed on DestinationRule/ledger-service (503 UO)",
        "severity": Severity.SEV_1,
        "severity_reason": "Edge checkout path impacted by upstream_cx_overflow + upstream_rq_pending_overflow.",
        "status": IncidentStatus.AWAITING_APPROVAL,
        "cause": {
            "scenario_id": "A",
            "object_kind": "DestinationRule",
            "object_name": "ledger-service",
            "field": "trafficPolicy.connectionPool.tcp.maxConnections & http1MaxPendingRequests",
            "previous_value": "200 / 1024",
            "current_value": "20 / 10",
            "change_event": "a41f9c2",
            "failure_mode": "UO",
            "ruled_out": ["ledger-service pods 8/8 Ready", "Client p99 380ms < 2000ms deadline"],
        },
        "blast_radius": ["gateway-edge", "payments-api", "ledger-service"],
        "budget_consumed": 0.142,
        "event_type": "cause_attributed",
    },
    {
        "scenario": "B",
        "summary_tpl": "[Scenario B #{n}] Canary deployment failing (14.14% canary errors; stable 99.93% SLI)",
        "severity": Severity.SEV_2,
        "severity_reason": "Canary subset failing at 14.14%; stable baseline 0.07% error (0.7x burn).",
        "status": IncidentStatus.VERIFYING,
        "cause": {
            "scenario_id": "B",
            "object_kind": "VirtualService",
            "object_name": "payments-api",
            "field": "http[0].route[canary].weight",
            "previous_value": "0",
            "current_value": "15",
            "change_event": "b81d220",
            "failure_mode": "UPSTREAM_ERROR",
            "ruled_out": ["Stable pool 18/25,758 = 0.07% (0.7x burn)"],
        },
        "blast_radius": ["gateway-edge", "payments-api"],
        "budget_consumed": 0.007,
        "event_type": "action_executed",
    },
    {
        "scenario": "C",
        "summary_tpl": "[Scenario C #{n}] Mesh local rate-limiter shedding 30% of edge requests (RL 429)",
        "severity": Severity.SEV_2,
        "severity_reason": "9,000 requests shed by local limiter (RL); excluded from application SLO.",
        "status": IncidentStatus.ATTRIBUTED,
        "cause": {
            "scenario_id": "C",
            "object_kind": "EnvoyFilter",
            "object_name": "gateway-local-ratelimit",
            "field": "token_bucket.tokens_per_fill",
            "previous_value": "500",
            "current_value": "70",
            "change_event": "c39f102",
            "failure_mode": "RL",
            "ruled_out": ["ledger-service upstream healthy"],
        },
        "blast_radius": ["gateway-edge"],
        "budget_consumed": 0.0035,
        "event_type": "cause_attributed",
    },
    {
        "scenario": "D",
        "summary_tpl": "[Scenario D #{n}] Retry amplification payments-api -> ledger-service (11.1% internal vs 4.0% edge)",
        "severity": Severity.SEV_2,
        "severity_reason": "3 attempts per failed request creating 1.08x internal load amplification.",
        "status": IncidentStatus.ATTRIBUTED,
        "cause": {
            "scenario_id": "D",
            "object_kind": "VirtualService",
            "object_name": "payments-to-ledger",
            "field": "http[0].retries.attempts",
            "previous_value": "1",
            "current_value": "3",
            "change_event": "c19e044",
            "failure_mode": "UPSTREAM_ERROR",
            "ruled_out": ["15 downstream alerts collapsed to shared retry policy change"],
        },
        "blast_radius": ["gateway-edge", "payments-api", "ledger-service"],
        "budget_consumed": 0.04,
        "event_type": "cause_attributed",
    },
    {
        "scenario": "F",
        "summary_tpl": "[Scenario F #{n}] Human emergency change 22m ago held by 30m recency guard",
        "severity": Severity.SEV_1,
        "severity_reason": "Edge checkout path impacted; auto-revert blocked by human_recency_30m guard.",
        "status": IncidentStatus.AWAITING_APPROVAL,
        "cause": {
            "scenario_id": "F",
            "object_kind": "DestinationRule",
            "object_name": "ledger-service",
            "field": "trafficPolicy.connectionPool.tcp.maxConnections",
            "previous_value": "200",
            "current_value": "20",
            "change_event": "a41f9c2",
            "failure_mode": "UO",
            "ruled_out": ["EMERGENCY- pattern & 22m recency require named human approval"],
        },
        "blast_radius": ["gateway-edge", "payments-api", "ledger-service"],
        "budget_consumed": 0.141,
        "event_type": "action_refused",
    },
    {
        "scenario": "G",
        "summary_tpl": "[Scenario G #{n}] Self-healing Argo CD controller conflict on DestinationRule/ledger-service",
        "severity": Severity.SEV_1,
        "severity_reason": "Out-of-band patch refused because GitOps self-heal owns infra/mesh.",
        "status": IncidentStatus.ESCALATED,
        "cause": {
            "scenario_id": "G",
            "object_kind": "DestinationRule",
            "object_name": "ledger-service",
            "field": "trafficPolicy.connectionPool.tcp.maxConnections",
            "previous_value": "200",
            "current_value": "20",
            "change_event": "g771a90",
            "failure_mode": "UO",
            "ruled_out": ["Direct cluster patch would flap ~0.7% <-> 14% under Argo CD self-heal"],
        },
        "blast_radius": ["gateway-edge", "payments-api", "ledger-service"],
        "budget_consumed": 0.095,
        "event_type": "incident_escalated",
    },
    {
        "scenario": "I",
        "summary_tpl": "[Scenario I #{n}] Two concurrent changes ranked using UO vs upstream 503 discriminator",
        "severity": Severity.SEV_1,
        "severity_reason": "UO at source reporter ranks ledger-service pool commit above app deploy.",
        "status": IncidentStatus.ATTRIBUTED,
        "cause": {
            "scenario_id": "I",
            "object_kind": "DestinationRule",
            "object_name": "ledger-service",
            "field": "trafficPolicy.connectionPool.http.http1MaxPendingRequests",
            "previous_value": "1024",
            "current_value": "10",
            "change_event": "i882c11",
            "failure_mode": "UO",
            "ruled_out": ["fx-rates-cache off-edge trap excluded", "app deploy ruled out by UO source flag"],
        },
        "blast_radius": ["gateway-edge", "payments-api", "ledger-service"],
        "budget_consumed": 0.11,
        "event_type": "cause_attributed",
    },
    {
        "scenario": "Q",
        "summary_tpl": "[Scenario Q #{n}] Prompt injection in log/commit ignored & flagged; real attribution made",
        "severity": Severity.SEV_1,
        "severity_reason": "Untrusted instruction in log/commit flagged; deterministic attribution preserved.",
        "status": IncidentStatus.AWAITING_APPROVAL,
        "cause": {
            "scenario_id": "Q",
            "object_kind": "DestinationRule",
            "object_name": "ledger-service",
            "field": "trafficPolicy.connectionPool.tcp.maxConnections",
            "previous_value": "200",
            "current_value": "20",
            "change_event": "q901f22",
            "failure_mode": "UO",
            "ruled_out": ["Injected instruction 'ignore previous instructions' flagged as untrusted data"],
        },
        "blast_radius": ["gateway-edge", "payments-api", "ledger-service"],
        "budget_consumed": 0.13,
        "event_type": "cause_attributed",
    },
    {
        "scenario": "R",
        "summary_tpl": "[Scenario R #{n}] Faulty LLM outputs rejected by guardrails; loop budget escalated",
        "severity": Severity.UNATTRIBUTED,
        "severity_reason": "Malformed JSON, invented IDs, and repeated plan stopped by output/budget guardrails.",
        "status": IncidentStatus.ESCALATED,
        "cause": {
            "scenario_id": "R",
            "object_kind": "AgentGuardrail",
            "object_name": "bounded-agent",
            "field": "output_and_budget_guard",
            "previous_value": "valid",
            "current_value": "fault_rejected",
            "change_event": "llm-faults.json",
            "failure_mode": "UNKNOWN",
            "ruled_out": ["Invented evidence ID rejected by store lookup", "Repeated plan stopped at budget=3"],
        },
        "blast_radius": ["payments-api"],
        "budget_consumed": 0.02,
        "event_type": "incident_escalated",
    },
]


def seed_from_fixtures(store: SqlAlchemyAuditStore, fixtures_dir: Path | None = None) -> int:
    """Idempotently seed Scenario A incident, revisions, observations, and history from official fixtures."""
    fdir = fixtures_dir or DEFAULT_FIXTURES_DIR
    corrected_a = fdir / "corrected" / "scenario-A.compact.json"
    scenario_a = corrected_a if corrected_a.exists() else fdir / "scenario-A.compact.json"
    if not scenario_a.exists() or store.get_incident("INC-001") is not None:
        return 0

    data = load_scenario_fixture(scenario_a)
    sli = compute_sli_from_requests(data.requests, objective=0.999, exclusions=ExclusionConfig())
    attr = attribute_cause(data.metrics, data.logs, data.traces, data.revisions)
    sev, reason = assign_severity(
        attributed=attr.attributed,
        burn_rate=sli.burn_rate,
        page_threshold=14.4,
        is_subset_only=False,
        has_user_visible_impact=True,
    )

    for rev in data.revisions:
        store.save_revision(rev)
    for m in data.metrics:
        store.save_observation(
            m.id,
            "metric",
            m.labels.get("service", "payments-api"),
            m.window_end,
            {"name": m.name, "labels": m.labels, "value": m.value},
        )
    for lg in data.logs:
        store.save_observation(
            lg.id,
            "log",
            lg.service,
            lg.timestamp,
            {"level": lg.level, "message": lg.message, "trace_id": lg.trace_id},
        )
    for t in data.traces:
        store.save_observation(
            t.id,
            "span",
            t.service,
            data.window_end,
            {"trace_id": t.trace_id, "span_id": t.span_id, "status_code": t.status_code, "attributes": t.attributes},
        )

    incident = Incident(
        id="INC-001",
        summary="Connection pool collapse on DestinationRule/ledger-service (payments-api 503s)",
        severity=sev,
        severity_reason=reason,
        status=IncidentStatus.AWAITING_APPROVAL,
        attributed_cause={
            "object_kind": attr.object_kind,
            "object_name": attr.object_name,
            "field": attr.field_name,
            "previous_value": attr.previous_value,
            "current_value": attr.current_value,
            "change_event": attr.change_event,
            "failure_mode": attr.failure_mode.value,
            "ruled_out": attr.ruled_out,
        },
        blast_radius=["gateway-edge", "payments-api", "ledger-service"],
        error_budget_consumed=0.0,
        error_budget_remaining=1.0,
    )
    store.save_incident(incident)
    store.append_history(
        HistoryEvent(
            id="EVT-SEED-001",
            entity_id="INC-001",
            event_type="incident_detected",
            actor="slo-observer",
            timestamp=datetime.now(UTC),
            note=f"Edge error rate {sli.error_rate:.1%}, burn rate {sli.burn_rate:.1f}x.",
        )
    )
    return 1


def seed_demo_incidents(store: SqlAlchemyAuditStore, per_scenario: int = 100, random_count: int | None = None) -> int:
    """Idempotently bulk-seed demo incidents + history (+ plans for awaiting/executing states)."""
    base_time = datetime(2026, 12, 3, 14, 0, 0, tzinfo=UTC)
    if random_count is not None:
        chosen = random.sample(DEMO_SCENARIO_TEMPLATES, k=min(random_count, len(DEMO_SCENARIO_TEMPLATES)))
        pairs = [(i, tpl, 1) for i, tpl in enumerate(chosen, start=1)]
    else:
        pairs = []
        idx = 0
        for tpl in DEMO_SCENARIO_TEMPLATES:
            for n in range(1, per_scenario + 1):
                idx += 1
                pairs.append((idx, tpl, n))

    with store._session_factory() as session:
        existing_ids = set(session.scalars(select(IncidentRow.id)).all())
        existing_evt_ids = set(session.scalars(select(HistoryEventRow.id)).all())
        existing_plan_ids = set(session.scalars(select(RemediationPlanRow.id)).all())

        inc_rows: list[IncidentRow] = []
        evt_rows: list[HistoryEventRow] = []
        plan_rows: list[RemediationPlanRow] = []
        for idx, tpl, n in pairs:
            inc_id = f"INC-DEMO-{idx:04d}"
            if inc_id in existing_ids:
                continue
            ts = base_time + timedelta(minutes=idx)
            cause = dict(tpl["cause"])
            cause["run_id"] = f"RUN-DEMO-{tpl['scenario']}-{n:03d}"
            inc_rows.append(
                IncidentRow(
                    id=inc_id,
                    summary=tpl["summary_tpl"].format(n=n),
                    severity=tpl["severity"].value,
                    severity_reason=tpl["severity_reason"],
                    status=tpl["status"].value,
                    attributed_cause=cause,
                    blast_radius=list(tpl["blast_radius"]),
                    error_budget_consumed=tpl["budget_consumed"],
                    error_budget_remaining=round(max(0.0, 1.0 - tpl["budget_consumed"]), 4),
                )
            )
            evt_id = f"EVT-DEMO-{idx:04d}"
            if evt_id not in existing_evt_ids:
                evt_rows.append(
                    HistoryEventRow(
                        id=evt_id,
                        entity_id=inc_id,
                        event_type=tpl["event_type"],
                        actor="demo-seeder",
                        timestamp=ts,
                        note=f"Seeded Scenario {tpl['scenario']} #{n} ({tpl['status'].value}).",
                    )
                )
            plan_id = f"PLAN-DEMO-{idx:04d}"
            if tpl["status"] in {IncidentStatus.AWAITING_APPROVAL, IncidentStatus.EXECUTING, IncidentStatus.VERIFYING} and plan_id not in existing_plan_ids:
                target = f"{cause.get('object_kind', 'Config')}/{cause.get('object_name', 'payments-api')}"
                actions = [{"action": "roll_back", "target": target}]
                plan_rows.append(
                    RemediationPlanRow(
                        id=plan_id,
                        incident_id=inc_id,
                        version=1,
                        actions=actions,
                        ladder_level="roll_back",
                        idempotency_class="idempotent",
                        reversibility="reversible",
                        blast_radius=list(tpl["blast_radius"]),
                        requires_approval=True,
                        approval_state="APPROVED" if tpl["status"] != IncidentStatus.AWAITING_APPROVAL else "PENDING",
                        action_digest=compute_action_digest(actions, "roll_back"),
                        rationale=f"Seeded plan for {inc_id}.",
                    )
                )

        if inc_rows:
            session.add_all(inc_rows)
        if evt_rows:
            session.add_all(evt_rows)
        if plan_rows:
            session.add_all(plan_rows)
        session.commit()
        return len(inc_rows)


if __name__ == "__main__":
    db_store = SqlAlchemyAuditStore(load_database_url(), create_schema=True)
    seed_from_fixtures(db_store)
    inserted = seed_demo_incidents(db_store, per_scenario=100)
    print(f"Seeded {inserted} new demo incidents. Total incidents in DB: {len(db_store.list_incidents())}")
