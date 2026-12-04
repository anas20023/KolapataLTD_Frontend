from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from cha_bagan.domain.telemetry_ingest import NormalizedSpan


@dataclass
class QueryBudget:
    max_queries: int = 20
    max_rows_per_query: int = 1000
    queries_executed: list[dict[str, Any]] = field(default_factory=list)

    def record_query(self, engine: str, query: str, row_count: int) -> None:
        if len(self.queries_executed) >= self.max_queries:
            raise RuntimeError(f"Query budget exceeded (max_queries={self.max_queries}).")
        self.queries_executed.append(
            {
                "engine": engine,
                "query": query,
                "rows": min(row_count, self.max_rows_per_query),
                "truncated": row_count > self.max_rows_per_query,
            }
        )


@dataclass(frozen=True)
class CorrelationReport:
    joined_traces: dict[str, list[NormalizedSpan]]
    joined_logs_by_trace: dict[str, list[dict[str, Any]]]
    orphan_client_spans: list[str]
    join_gaps: list[str]
    observed_edges: list[tuple[str, str]]
    queries: list[dict[str, Any]]


def correlate_evidence(
    *,
    spans: list[NormalizedSpan],
    logs: list[dict[str, Any]],
    expected_metrics: list[str] | None = None,
    available_metrics: set[str] | None = None,
    budget: QueryBudget | None = None,
) -> CorrelationReport:
    """Correlate spans and logs by trace_id/request_id and report explicit join or stats gaps."""
    qb = budget or QueryBudget()
    qb.record_query("TraceQL", '{ status = error }', len(spans))
    qb.record_query("LogQL", '{ service != "" }', len(logs))

    joined_traces: dict[str, list[NormalizedSpan]] = {}
    for sp in spans:
        joined_traces.setdefault(sp.trace_id, []).append(sp)

    joined_logs: dict[str, list[dict[str, Any]]] = {}
    join_gaps: list[str] = []
    for lg in logs:
        tid = lg.get("trace_id")
        if tid and tid in joined_traces:
            joined_logs.setdefault(str(tid), []).append(lg)
        else:
            join_gaps.append(f"unjoined_log:{lg.get('service')}:{tid or 'missing_trace_id'}")

    server_parents = {sp.parent_span_id for sp in spans if "SERVER" in sp.kind.upper()}
    orphan_clients: list[str] = []
    edges: set[tuple[str, str]] = set()
    span_by_id = {sp.span_id: sp for sp in spans}

    for sp in spans:
        if sp.parent_span_id and sp.parent_span_id in span_by_id:
            parent = span_by_id[sp.parent_span_id]
            if parent.service != sp.service:
                edges.add((parent.service, sp.service))
        if "CLIENT" in sp.kind.upper() and sp.span_id not in server_parents:
            orphan_clients.append(sp.span_id)
            join_gaps.append(f"orphan_client_span:{sp.span_id}")

    if not spans:
        join_gaps.append("missing_trace_spans")
    if not logs:
        join_gaps.append("missing_log_lines")

    if expected_metrics and available_metrics is not None:
        for m in expected_metrics:
            if m not in available_metrics:
                join_gaps.append(f"missing_metric:{m}")

    return CorrelationReport(
        joined_traces=joined_traces,
        joined_logs_by_trace=joined_logs,
        orphan_client_spans=orphan_clients,
        join_gaps=join_gaps,
        observed_edges=sorted(edges),
        queries=list(qb.queries_executed),
    )
