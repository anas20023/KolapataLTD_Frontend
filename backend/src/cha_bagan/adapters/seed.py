from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from cha_bagan.adapters.db import SqlAlchemyAuditStore
from cha_bagan.adapters.fixture_loader import load_scenario_fixture
from cha_bagan.domain.attribution import attribute_cause
from cha_bagan.domain.blast_radius import assign_severity
from cha_bagan.domain.models import HistoryEvent, Incident, IncidentStatus
from cha_bagan.domain.sli import ExclusionConfig, compute_sli_from_requests

DEFAULT_FIXTURES_DIR = Path(__file__).resolve().parents[3] / "docs" / "problem-statement" / "fixtures"


def seed_from_fixtures(store: SqlAlchemyAuditStore, fixtures_dir: Path | None = None) -> int:
    """Idempotently seed Scenario A incident and history from official fixtures if absent."""
    fdir = fixtures_dir or DEFAULT_FIXTURES_DIR
    scenario_a = fdir / "scenario-A.compact.json"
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
            timestamp=datetime.now(timezone.utc),
            note=f"Edge error rate {sli.error_rate:.1%}, burn rate {sli.burn_rate:.1f}x.",
        )
    )
    return 1
