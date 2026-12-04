from __future__ import annotations

from collections import Counter

from cha_bagan.adapters.db import SqlAlchemyAuditStore
from cha_bagan.adapters.seed import seed_demo_incidents


def test_seed_900_demo_incidents_across_9_scenarios() -> None:
    store = SqlAlchemyAuditStore("sqlite:///:memory:")
    inserted = seed_demo_incidents(store, per_scenario=100)
    assert inserted == 900

    incidents = store.list_incidents()
    assert len(incidents) == 900

    counts = Counter((i.attributed_cause or {}).get("scenario_id") for i in incidents)
    assert counts == {s: 100 for s in ("A", "B", "C", "D", "F", "G", "I", "Q", "R")}

    # Idempotent on re-run
    assert seed_demo_incidents(store, per_scenario=100) == 0
    assert len(store.get_history("INC-DEMO-0001")) == 1
