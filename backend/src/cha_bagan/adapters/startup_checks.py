from __future__ import annotations

import logging
import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

import httpx
from sqlalchemy.exc import SQLAlchemyError

from cha_bagan.adapters.db import ENV_PATH, SqlAlchemyAuditStore

logger = logging.getLogger("cha_bagan.startup")


@dataclass(frozen=True)
class ServiceCheckResult:
    service: str
    target: str
    connected: bool
    configured: bool
    reason: str


def _sanitize_url(raw_url: str) -> str:
    parsed = urlparse(raw_url)
    host = parsed.hostname or raw_url
    port = f":{parsed.port}" if parsed.port else ""
    path = parsed.path if parsed.path and parsed.path != "/" else ""
    return f"{parsed.scheme}://{host}{port}{path}" if parsed.scheme else f"{host}{port}"


def load_env_map(env_path: Path = ENV_PATH) -> dict[str, str]:
    merged: dict[str, str] = {}
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            s = line.strip()
            if not s or s.startswith("#") or "=" not in s:
                continue
            k, v = s.split("=", 1)
            merged[k.strip()] = v.strip().strip("\"'")
    for k, v in os.environ.items():
        merged[k] = v
    return merged


def _default_http_probe(url: str) -> tuple[bool, str]:
    try:
        resp = httpx.get(url, timeout=2.0)
        if resp.status_code < 500:
            return True, f"HTTP {resp.status_code}"
        return False, f"HTTP {resp.status_code}"
    except (httpx.HTTPError, OSError) as exc:
        return False, f"{type(exc).__name__}: {exc}"


EXTERNAL_HTTP_SERVICES: list[tuple[str, str, str]] = [
    ("OTel Collector", "OTEL_EXPORTER_OTLP_ENDPOINT", ""),
    ("Prometheus", "PROMETHEUS_URL", "/-/ready"),
    ("Loki", "LOKI_URL", "/ready"),
    ("Tempo", "TEMPO_URL", "/ready"),
    ("Git Server", "GIT_BASE_URL", "/"),
    ("LLM Provider", "LLM_BASE_URL", "/models"),
]


def check_external_services(
    store: SqlAlchemyAuditStore,
    *,
    env_map: dict[str, str] | None = None,
    http_probe: Callable[[str], tuple[bool, str]] | None = None,
    emit: Callable[[str], None] = print,
) -> list[ServiceCheckResult]:
    """Verify PostgreSQL and any configured external services before serving requests."""
    env = env_map if env_map is not None else load_env_map()
    probe = http_probe or _default_http_probe
    results: list[ServiceCheckResult] = []

    # 1. Critical PostgreSQL / DB store
    db_target = _sanitize_url(str(store.engine.url.render_as_string(hide_password=True)))
    try:
        store.ping()
        res = ServiceCheckResult("PostgreSQL", db_target, True, True, "SELECT 1 ok")
        msg = f"[STARTUP] PostgreSQL ({db_target}): CONNECTED"
        logger.info(msg)
        emit(msg)
    except (SQLAlchemyError, OSError) as exc:
        reason = f"{type(exc).__name__}: {exc}"
        res = ServiceCheckResult("PostgreSQL", db_target, False, True, reason)
        msg = f"[STARTUP] PostgreSQL ({db_target}): NOT CONNECTED - {reason}"
        logger.error(msg)
        emit(msg)
    results.append(res)

    # 2. Optional configured HTTP services
    for name, env_key, health_suffix in EXTERNAL_HTTP_SERVICES:
        raw = env.get(env_key, "").strip()
        if not raw:
            res = ServiceCheckResult(name, "not configured", True, False, "Skipped (fixture/local mode)")
            msg = f"[STARTUP] {name}: SKIPPED (not configured; using fixture/local mode)"
            logger.info(msg)
            emit(msg)
            results.append(res)
            continue

        safe_target = _sanitize_url(raw)
        probe_url = raw.rstrip("/") + health_suffix
        ok, reason = probe(probe_url)
        res = ServiceCheckResult(name, safe_target, ok, True, reason)
        if ok:
            msg = f"[STARTUP] {name} ({safe_target}): CONNECTED ({reason})"
            logger.info(msg)
        else:
            msg = f"[STARTUP] {name} ({safe_target}): NOT CONNECTED - {reason}"
            logger.warning(msg)
        emit(msg)
        results.append(res)

    return results + _check_gemini(env, emit)


def _check_gemini(env: dict[str, str], emit: Callable[[str], None]) -> list[ServiceCheckResult]:
    api_key = env.get("GEMINI_API_KEY", "").strip()
    model = env.get("GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite"
    if api_key:
        res = ServiceCheckResult("Gemini API", model, True, True, "GEMINI_API_KEY configured (never printed)")
        msg = f"[STARTUP] Gemini API ({model}): CONFIGURED"
        logger.info(msg)
    else:
        res = ServiceCheckResult("Gemini API", model, False, False, "GEMINI_API_KEY not set; using rules-fallback")
        msg = f"[STARTUP] Gemini API ({model}): SKIPPED (GEMINI_API_KEY not set; rules-fallback)"
        logger.info(msg)
    emit(msg)
    return [res]
