from __future__ import annotations

import os
from typing import Any

import httpx


class LiveTelemetryAdapter:
    """HTTPX adapters for local OTel Collector, Prometheus, Loki, and Tempo backends (never queries production)."""

    def __init__(
        self,
        prometheus_url: str | None = None,
        loki_url: str | None = None,
        tempo_url: str | None = None,
        otlp_endpoint: str | None = None,
        timeout_s: float = 5.0,
    ) -> None:
        self.prometheus_url = (prometheus_url if prometheus_url is not None else os.getenv("PROMETHEUS_URL", "")).rstrip("/")
        self.loki_url = (loki_url if loki_url is not None else os.getenv("LOKI_URL", "")).rstrip("/")
        self.tempo_url = (tempo_url if tempo_url is not None else os.getenv("TEMPO_URL", "")).rstrip("/")
        self.otlp_endpoint = (otlp_endpoint if otlp_endpoint is not None else os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "")).rstrip("/")
        self.timeout_s = timeout_s

    def emit_otlp_signals(self, signal: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Push OTLP HTTP/JSON telemetry (traces, logs, or metrics) to the local OTel Collector if configured."""
        if not self.otlp_endpoint:
            return {"status": "degraded", "reason": "OTEL_EXPORTER_OTLP_ENDPOINT not configured"}
        suffix = {"traces": "/v1/traces", "logs": "/v1/logs", "metrics": "/v1/metrics"}.get(signal, "/v1/traces")
        url = self.otlp_endpoint if self.otlp_endpoint.endswith(suffix) else f"{self.otlp_endpoint}{suffix}"
        try:
            r = httpx.post(url, json=payload, timeout=self.timeout_s)
            r.raise_for_status()
            return {"status": "ok", "signal": signal, "http_status": r.status_code}
        except (httpx.HTTPError, ValueError) as exc:
            return {"status": "degraded", "reason": f"{type(exc).__name__}: {exc}"}

    def query_prometheus_instant(self, query: str) -> dict[str, Any]:
        if not self.prometheus_url:
            return {"status": "degraded", "reason": "PROMETHEUS_URL not configured", "result": []}
        try:
            r = httpx.get(
                f"{self.prometheus_url}/api/v1/query",
                params={"query": query},
                timeout=self.timeout_s,
            )
            r.raise_for_status()
            data = r.json().get("data", {}).get("result", [])
            return {"status": "ok", "query": query, "result": data}
        except (httpx.HTTPError, ValueError) as exc:
            return {"status": "degraded", "reason": f"{type(exc).__name__}: {exc}", "result": []}

    def query_prometheus_range(self, query: str, start: str, end: str, step: str = "60s") -> dict[str, Any]:
        if not self.prometheus_url:
            return {"status": "degraded", "reason": "PROMETHEUS_URL not configured", "result": []}
        try:
            r = httpx.get(
                f"{self.prometheus_url}/api/v1/query_range",
                params={"query": query, "start": start, "end": end, "step": step},
                timeout=self.timeout_s,
            )
            r.raise_for_status()
            data = r.json().get("data", {}).get("result", [])
            return {"status": "ok", "query": query, "result": data}
        except (httpx.HTTPError, ValueError) as exc:
            return {"status": "degraded", "reason": f"{type(exc).__name__}: {exc}", "result": []}

    def query_loki_range(self, query: str, start: str, end: str, limit: int = 50) -> dict[str, Any]:
        if not self.loki_url:
            return {"status": "degraded", "reason": "LOKI_URL not configured", "result": []}
        try:
            r = httpx.get(
                f"{self.loki_url}/loki/api/v1/query_range",
                params={"query": query, "start": start, "end": end, "limit": limit},
                timeout=self.timeout_s,
            )
            r.raise_for_status()
            data = r.json().get("data", {}).get("result", [])
            return {"status": "ok", "query": query, "result": data}
        except (httpx.HTTPError, ValueError) as exc:
            return {"status": "degraded", "reason": f"{type(exc).__name__}: {exc}", "result": []}

    def search_tempo_traces(self, traceql: str, limit: int = 20) -> dict[str, Any]:
        if not self.tempo_url:
            return {"status": "degraded", "reason": "TEMPO_URL not configured", "traces": []}
        try:
            r = httpx.get(
                f"{self.tempo_url}/api/search",
                params={"q": traceql, "limit": limit},
                timeout=self.timeout_s,
            )
            r.raise_for_status()
            return {"status": "ok", "query": traceql, "traces": r.json().get("traces", [])}
        except (httpx.HTTPError, ValueError) as exc:
            return {"status": "degraded", "reason": f"{type(exc).__name__}: {exc}", "traces": []}
