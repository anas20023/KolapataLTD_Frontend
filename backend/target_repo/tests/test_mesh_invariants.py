"""Trusted mesh safety & invariant tests executed in isolated candidate validation."""

from __future__ import annotations

from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]


def _load_yaml(rel_path: str) -> dict:
    data = yaml.safe_load((REPO_ROOT / rel_path).read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def test_destination_rules_meet_pool_capacity_invariants() -> None:
    for rel in (
        "manifests/destinationrules/ledger-service.yaml",
        "manifests/destinationrules/kyc-service.yaml",
        "manifests/destinationrules/fx-rates-service.yaml",
    ):
        doc = _load_yaml(rel)
        assert doc["kind"] == "DestinationRule"
        cp = doc["spec"]["trafficPolicy"]["connectionPool"]
        tcp_max = int(cp["tcp"]["maxConnections"])
        assert tcp_max >= 100, f"{rel}: maxConnections {tcp_max} below concurrency floor 100"
        http = cp["http"]
        if "http1MaxPendingRequests" in http:
            assert int(http["http1MaxPendingRequests"]) >= 100, f"{rel}: http1MaxPendingRequests below 100"
        if "http2MaxRequests" in http:
            assert int(http["http2MaxRequests"]) >= 100, f"{rel}: http2MaxRequests below 100"
        subsets = {s["name"]: s["labels"]["version"] for s in doc["spec"].get("subsets", []) if "name" in s}
        if "stable" in subsets and "canary" in subsets:
            assert "42" not in str(subsets["canary"]) and "19" not in str(subsets["canary"])


def test_envoy_rate_limit_invariants() -> None:
    doc = _load_yaml("manifests/envoyfilters/gateway-local-ratelimit.yaml")
    assert doc["kind"] == "EnvoyFilter"
    tokens = int(doc["spec"]["token_bucket"]["tokens_per_fill"])
    assert tokens >= 100, f"tokens_per_fill={tokens} causes 429 shedding under 100rps baseline"


def test_virtual_service_retry_and_timeout_invariants() -> None:
    for rel in (
        "manifests/virtualservices/payments-to-ledger.yaml",
        "manifests/virtualservices/payments-to-settlement.yaml",
    ):
        doc = _load_yaml(rel)
        assert doc["kind"] == "VirtualService"
        route = doc["spec"]["http"][0]
        attempts = int(route["retries"]["attempts"])
        assert attempts <= 1, f"{rel}: retry attempts={attempts} risks retry amplification"
