from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Any

from cha_bagan.adapters.db import SqlAlchemyAuditStore, load_database_url
from cha_bagan.adapters.telemetry_meta import trace_stage

logger = logging.getLogger("cha_bagan.worker")


class OutboxWorker:
    """Separate worker process claiming DB outbox jobs with idempotent execution & heartbeats."""

    def __init__(
        self,
        store: SqlAlchemyAuditStore,
        worker_id: str = "worker-1",
        handler: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self.store = store
        self.worker_id = worker_id
        self.handler = handler or (lambda _evt: None)
        self.processed_ids: set[str] = set()

    def run_once(self, limit: int = 10) -> int:
        self.store.record_worker_heartbeat(self.worker_id)
        jobs = self.store.claim_pending_outbox(limit=limit)
        count = 0
        for job in jobs:
            job_id = job["id"]
            with trace_stage("worker.outbox", {"job_id": job_id, "event_type": job["event_type"]}):
                if job_id not in self.processed_ids:
                    self.handler(job)
                    self.processed_ids.add(job_id)
                self.store.mark_outbox_done(job_id)
                count += 1
        return count

    def run_forever(self, poll_interval_s: float = 2.0) -> None:
        self.store.requeue_stuck_outbox()
        logger.info("Worker %s started", self.worker_id)
        while True:
            self.run_once()
            time.sleep(poll_interval_s)


if __name__ == "__main__":
    from cha_bagan.adapters.autonomous import AutonomousOrchestrator

    db_store = SqlAlchemyAuditStore(load_database_url(), create_schema=False)
    orchestrator = AutonomousOrchestrator(db_store)
    logger.info("Starting autonomous standalone worker loop")
    while True:
        orchestrator.run_once(emit_baseline=True, force_inject=False)
        time.sleep(2.0)
