from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from opentelemetry import metrics, trace
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider

_RESOURCE = Resource.create({"service.name": "cha-bagan-ops-ai"})
_TRACER_PROVIDER = TracerProvider(resource=_RESOURCE)
_METER_PROVIDER = MeterProvider(resource=_RESOURCE)
trace.set_tracer_provider(_TRACER_PROVIDER)
metrics.set_meter_provider(_METER_PROVIDER)

tracer = trace.get_tracer("cha_bagan.ops")
meter = metrics.get_meter("cha_bagan.ops")
stage_counter = meter.create_counter("cha_bagan_stage_executions_total")


@contextmanager
def trace_stage(stage: str, attributes: dict[str, Any] | None = None) -> Iterator[Any]:
    """Emit an OTel span and counter for a pipeline stage, tool call, or model call."""
    with tracer.start_as_current_span(f"stage.{stage}") as span:
        if attributes:
            for k, v in attributes.items():
                if any(secret in k.lower() for secret in ("token", "secret", "password", "key")):
                    continue
                span.set_attribute(k, str(v))
        stage_counter.add(1, {"stage": stage})
        yield span
