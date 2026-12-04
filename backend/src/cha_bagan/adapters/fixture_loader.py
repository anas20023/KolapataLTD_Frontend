from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from cha_bagan.domain.models import (
    ConfigRevision,
    LogLine,
    MetricSeries,
    RequestObservation,
    TraceSpan,
)


def _parse_iso_utc(value: str) -> datetime:
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class FixtureScenario:
    def __init__(self, raw: dict[str, Any]) -> None:
        self.raw = raw
        window = raw.get("window", {})
        self.window_start = _parse_iso_utc(window["start"]) if "start" in window else datetime.now(timezone.utc)
        self.window_end = _parse_iso_utc(window["end"]) if "end" in window else self.window_start
        self.requests = self._parse_requests(raw.get("request_observations", {}))
        self.metrics = self._parse_metrics(raw.get("metric_series", []))
        self.logs = self._parse_logs(raw.get("log_lines", []))
        self.traces = self._parse_traces(raw.get("trace_spans", []))
        self.revisions = self._parse_revisions(raw.get("config_revisions", []))

    def _parse_requests(self, block: dict[str, Any] | list[dict[str, Any]]) -> list[RequestObservation]:
        if isinstance(block, list):
            return [
                RequestObservation(
                    id=r["id"],
                    timestamp=_parse_iso_utc(r["timestamp"]),
                    route=r["route"],
                    service=r["service"],
                    outcome=r["outcome"],
                    attempt_number=int(r["attempt_number"]),
                    is_canary=bool(r["is_canary"]),
                    mesh_rejected=bool(r["mesh_rejected"]),
                    latency_ms=float(r["latency_ms"]),
                )
                for r in block
            ]
        columns = block.get("columns", [])
        rows = block.get("rows", [])
        out: list[RequestObservation] = []
        for idx, row in enumerate(rows, start=1):
            rec = dict(zip(columns, row))
            ts_val = rec["timestamp"]
            ts = (
                self.window_start + timedelta(seconds=int(ts_val))
                if isinstance(ts_val, (int, float))
                else _parse_iso_utc(str(ts_val))
            )
            out.append(
                RequestObservation(
                    id=f"REQ-{idx:05d}",
                    timestamp=ts,
                    route=str(rec["route"]),
                    service=str(rec["service"]),
                    outcome=str(rec["outcome"]),
                    attempt_number=int(rec["attempt_number"]),
                    is_canary=bool(rec["is_canary"]),
                    mesh_rejected=bool(rec["mesh_rejected"]),
                    latency_ms=float(rec["latency_ms"]),
                )
            )
        return out

    def _parse_metrics(self, items: list[dict[str, Any]]) -> list[MetricSeries]:
        return [
            MetricSeries(
                id=m["id"],
                name=m["name"],
                labels=dict(m.get("labels", {})),
                window_start=_parse_iso_utc(m["window_start"]),
                window_end=_parse_iso_utc(m["window_end"]),
                value=float(m["value"]),
            )
            for m in items
        ]

    def _parse_logs(self, items: list[dict[str, Any]]) -> list[LogLine]:
        return [
            LogLine(
                id=l["id"],
                timestamp=_parse_iso_utc(l["timestamp"]),
                service=l["service"],
                level=l["level"],
                message=l["message"],
                trace_id=l["trace_id"],
            )
            for l in items
        ]

    def _parse_traces(self, items: list[dict[str, Any]]) -> list[TraceSpan]:
        return [
            TraceSpan(
                id=t["id"],
                trace_id=t["trace_id"],
                span_id=t["span_id"],
                parent_span_id=t.get("parent_span_id"),
                service=t["service"],
                span_kind=t["span_kind"],
                status_code=t["status_code"],
                attributes=dict(t.get("attributes", {})),
            )
            for t in items
        ]

    def _parse_revisions(self, items: list[dict[str, Any]]) -> list[ConfigRevision]:
        return [
            ConfigRevision(
                id=c["id"],
                repository=c["repository"],
                path=c["path"],
                object_kind=c["object_kind"],
                object_name=c["object_name"],
                field_name=c["field"],
                previous_value=str(c["previous_value"]),
                current_value=str(c["current_value"]),
                commit_sha=c["commit_sha"],
                author=c["author"],
                committed_at=_parse_iso_utc(c["committed_at"]),
                message=c["message"],
                is_emergency=bool(c.get("is_emergency", False)),
            )
            for c in items
        ]


def load_scenario_fixture(path: Path) -> FixtureScenario:
    data = json.loads(path.read_text(encoding="utf-8"))
    return FixtureScenario(data)
