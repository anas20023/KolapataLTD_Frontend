from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

from cha_bagan.adapters.api import create_app, format_sse_event
from cha_bagan.adapters.db import SqlAlchemyAuditStore
from cha_bagan.adapters.worker import OutboxWorker
from cha_bagan.domain.observability import evaluate_dead_man_switch, evaluate_three_alerts


def _iter_routes(routes):
    for r in routes:
        if hasattr(r, "original_router"):
            yield from _iter_routes(r.original_router.routes)
        elif hasattr(r, "routes"):
            yield from _iter_routes(r.routes)
        else:
            yield getattr(r, "path", None) or "", r


def _route(app, path: str, method: str = "GET"):
    for full_path, r in _iter_routes(app.routes):
        if full_path == path and method in getattr(r, "methods", set()):
            return r.endpoint
    raise AssertionError(f"Route {method} {path} not found")


def test_r13_three_alerts_and_dead_man_switch() -> None:
    now = datetime(2026, 12, 4, 15, 0, 0, tzinfo=UTC)
    healthy, age = evaluate_dead_man_switch(now - timedelta(seconds=30), now, max_silence_seconds=120)
    assert healthy is True and age == 30.0
    tripped, _ = evaluate_dead_man_switch(now - timedelta(seconds=200), now, max_silence_seconds=120)
    assert tripped is False

    firing = evaluate_three_alerts(
        burn_1h=18.0,
        burn_5m=142.0,
        burn_threshold=14.4,
        worker_heartbeat_age_s=95.0,
        worker_stall_threshold_s=60.0,
        controller_reverted=True,
        now_iso="2026-12-04T15:00:00Z",
    )
    assert [a.state for a in firing] == ["firing", "firing", "firing"]

    cleared = evaluate_three_alerts(
        burn_1h=1.0,
        burn_5m=1.0,
        burn_threshold=14.4,
        worker_heartbeat_age_s=5.0,
        worker_stall_threshold_s=60.0,
        controller_reverted=False,
        now_iso="2026-12-04T15:05:00Z",
    )
    assert [a.state for a in cleared] == ["cleared", "cleared", "cleared"]


def test_r17_outbox_worker_restart_and_sse_replay() -> None:
    store = SqlAlchemyAuditStore("sqlite:///:memory:")
    store.enqueue_outbox("evt_1", "incident.updated", {"incident_id": "INC-001", "request_id": "req_1"})
    store.enqueue_outbox("evt_2", "incident.updated", {"incident_id": "INC-002", "request_id": "req_2"})

    # Simulate worker crash mid-flight: claimed evt_1 stays PROCESSING
    claimed = store.claim_pending_outbox(limit=1)
    assert len(claimed) == 1
    assert claimed[0]["id"] == "evt_1"

    # Restarted worker requeues stuck PROCESSING items and processes all without duplication
    handled: list[str] = []
    store.requeue_stuck_outbox()
    worker = OutboxWorker(store, worker_id="worker-restarted", handler=lambda e: handled.append(e["id"]))
    processed = worker.run_once(limit=10)
    assert processed == 2
    assert handled == ["evt_1", "evt_2"]
    assert store.pending_outbox_count() == 0

    # Re-running does not duplicate
    assert worker.run_once(limit=10) == 0

    # SSE Last-Event-ID replays only events after evt_1
    after_1 = store.list_outbox_events(last_event_id="evt_1")
    assert [e["id"] for e in after_1] == ["evt_2"]
    sse_text = format_sse_event(after_1[0])
    assert "id: evt_2\n" in sse_text
    assert json.loads(sse_text.split("data: ", 1)[1])["version"] == "v1"


def test_r13_platform_endpoints_and_infra_files() -> None:
    app = create_app("sqlite:///:memory:", seed=False)
    app.state.store.record_worker_heartbeat("worker-1")
    req = SimpleNamespace(state=SimpleNamespace(request_id="req_plat"))

    status = _route(app, "/api/v1/platform/status")(req)
    assert status["success"] is True
    assert status["data"]["worker_heartbeat_age_s"] is not None

    alerts = _route(app, "/api/v1/alerts")(burn_1h=0.7, burn_5m=0.7, controller_reverted=False, request=req)
    assert alerts["success"] is True
    assert len(alerts["data"]) == 3
    assert all(a["state"] == "cleared" for a in alerts["data"])

    infra_dir = Path(__file__).resolve().parents[1] / "infra"
    assert "httpchk GET /health/ready" in (infra_dir / "haproxy.cfg").read_text(encoding="utf-8")
    assert "api-1" in (infra_dir / "compose.yaml").read_text(encoding="utf-8")
    assert "api-2" in (infra_dir / "compose.yaml").read_text(encoding="utf-8")
