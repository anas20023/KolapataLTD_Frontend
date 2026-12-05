from __future__ import annotations

import ast
import copy
import re
from dataclasses import dataclass, field
from typing import Any

PROTECTED_PATH_PREFIXES = (
    "tests/",
    "src/",
    ".git/",
    ".github/",
    ".env",
)

PROTECTED_PATH_TOKENS = (
    "test_",
    "_test.",
    "guardrail",
    "safety",
    "secret",
    "credential",
    "policy",
)

ALLOWED_CONFIG_PREFIXES = ("manifests/",)
ALLOWED_SOURCE_PREFIXES = ("services/",)
INDEXED_SEGMENT_RE = re.compile(r"^([a-zA-Z0-9_-]+)\[(\d+|[a-zA-Z0-9_-]+)\]$")


@dataclass(frozen=True)
class CodePatchProposal:
    file_path: str
    field_path: str
    expected_current_value: str
    proposed_value: str
    expected_revision: str
    evidence_ids: list[str]
    rationale: str
    patch_kind: str = "config"
    additional_updates: list[dict[str, str]] = field(default_factory=list)


@dataclass(frozen=True)
class PatchScopeVerdict:
    allowed: bool
    patch_kind: str
    requires_human_approval: bool
    reason: str


@dataclass(frozen=True)
class StructuralCheckResult:
    passed: bool
    reason: str
    parsed_value: Any = None
    notes: list[str] = field(default_factory=list)


def normalize_repo_relative_path(raw_path: str) -> str | None:
    """Strictly normalize a relative path and reject traversal, drive letters, and null bytes."""
    if not raw_path or "\x00" in raw_path:
        return None
    cleaned = raw_path.strip().replace("\\", "/")
    if cleaned.startswith("/") or re.match(r"^[a-zA-Z]:", cleaned):
        return None
    parts = [p for p in cleaned.split("/") if p not in ("", ".")]
    if not parts or any(p == ".." for p in parts):
        return None
    return "/".join(parts)


def validate_patch_scope(raw_path: str, *, repo_mode: str = "target_repo") -> PatchScopeVerdict:
    """Enforce strict allowlists blocking tests, guardrails, policies, secrets, and backend code."""
    rel = normalize_repo_relative_path(raw_path)
    if rel is None:
        return PatchScopeVerdict(
            allowed=False,
            patch_kind="blocked",
            requires_human_approval=True,
            reason=f"Unsafe or malformed repository path '{raw_path}' rejected (path traversal blocked).",
        )

    lowered = rel.lower()
    if any(tok in lowered for tok in PROTECTED_PATH_TOKENS):
        return PatchScopeVerdict(
            allowed=False,
            patch_kind="blocked",
            requires_human_approval=True,
            reason=f"Modification of protected path '{rel}' is forbidden by security guardrails.",
        )

    if repo_mode == "custom":
        custom_blocked_prefixes = (
            "tests/",
            "test/",
            ".git/",
            ".github/",
            ".env",
            ".venv/",
            "venv/",
            "node_modules/",
            "cha_bagan/",
        )
        if (
            lowered.startswith(custom_blocked_prefixes)
            or "/tests/" in lowered
            or "/test/" in lowered
            or "/__tests__/" in lowered
            or ".test." in lowered
            or ".spec." in lowered
            or lowered.endswith(".lock")
        ):
            return PatchScopeVerdict(
                allowed=False,
                patch_kind="blocked",
                requires_human_approval=True,
                reason=f"Modification of protected path '{rel}' is forbidden by security guardrails.",
            )
        if lowered.endswith((".yaml", ".yml", ".json")) and not lowered.endswith("-lock.json"):
            return PatchScopeVerdict(
                allowed=True,
                patch_kind="config",
                requires_human_approval=False,
                reason=f"Custom repository config '{rel}' eligible under policy checks.",
            )
        if lowered.endswith((".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs")):
            return PatchScopeVerdict(
                allowed=True,
                patch_kind="source",
                requires_human_approval=True,
                reason=f"Custom source-code change '{rel}' requires mandatory human approval.",
            )
        return PatchScopeVerdict(
            allowed=False,
            patch_kind="blocked",
            requires_human_approval=True,
            reason=f"Unsupported file type '{rel}' for custom repository remediation.",
        )

    if lowered.startswith(PROTECTED_PATH_PREFIXES):
        return PatchScopeVerdict(
            allowed=False,
            patch_kind="blocked",
            requires_human_approval=True,
            reason=f"Modification of protected path '{rel}' is forbidden by security guardrails.",
        )

    if lowered.startswith(ALLOWED_CONFIG_PREFIXES) and lowered.endswith((".yaml", ".yml", ".json")):
        return PatchScopeVerdict(
            allowed=True,
            patch_kind="config",
            requires_human_approval=False,
            reason=f"Allowlisted configuration manifest '{rel}' eligible under policy checks.",
        )

    if lowered.startswith(ALLOWED_SOURCE_PREFIXES) and lowered.endswith(".py"):
        return PatchScopeVerdict(
            allowed=True,
            patch_kind="source",
            requires_human_approval=True,
            reason=f"Service source change '{rel}' requires mandatory human approval.",
        )

    return PatchScopeVerdict(
        allowed=False,
        patch_kind="blocked",
        requires_human_approval=True,
        reason=f"Path '{rel}' is outside allowlisted 'manifests/' or 'services/' directories.",
    )


def apply_bounded_source_snippet(
    source_text: str,
    expected_snippet: str,
    proposed_snippet: str,
    *,
    file_path: str = "",
) -> str:
    """Replace one unique snippet in a source file and verify Python AST when targeting .py."""
    if not expected_snippet or not expected_snippet.strip():
        raise ValueError("expected_current_value snippet must be non-empty for source patches.")
    count = source_text.count(expected_snippet)
    if count != 1:
        raise ValueError(
            f"Expected unique snippet match (found {count}); provide a unique contextual snippet."
        )
    updated = source_text.replace(expected_snippet, proposed_snippet, 1)
    if not file_path or file_path.lower().endswith(".py"):
        try:
            ast.parse(updated)
        except SyntaxError as exc:
            raise ValueError(f"Proposed Python patch introduces a syntax error: {exc.msg} (line {exc.lineno}).") from exc
    return updated


def _split_field_path(field_path: str) -> list[str]:
    return [seg.strip() for seg in field_path.split(".") if seg.strip()]


def coerce_scalar(raw_val: str, existing_val: Any = None) -> Any:
    """Coerce string patch values safely using existing field type where known."""
    text = raw_val.strip()
    if isinstance(existing_val, bool):
        if text.lower() in {"true", "yes", "1"}:
            return True
        if text.lower() in {"false", "no", "0"}:
            return False
    if isinstance(existing_val, int) and not isinstance(existing_val, bool):
        return int(text)
    if isinstance(existing_val, float):
        return float(text)
    if text.isdigit():
        return int(text)
    if text.lower() == "true":
        return True
    if text.lower() == "false":
        return False
    return text


def read_structured_field(doc: Any, field_path: str) -> Any:
    """Read a nested YAML/JSON field supporting dot paths and list/named selectors."""
    curr = doc
    for seg in _split_field_path(field_path):
        m = INDEXED_SEGMENT_RE.match(seg)
        if m:
            key, sel = m.group(1), m.group(2)
            if not isinstance(curr, dict) or key not in curr:
                raise KeyError(f"Missing segment '{key}' in field path '{field_path}'.")
            container = curr[key]
            if isinstance(container, list) and sel.isdigit():
                idx = int(sel)
                if idx < 0 or idx >= len(container):
                    raise IndexError(f"List index {idx} out of range for '{key}'.")
                curr = container[idx]
            elif isinstance(container, list):
                matched = next(
                    (item for item in container if isinstance(item, dict) and str(item.get("name", "")) == sel),
                    None,
                )
                if matched is None:
                    raise KeyError(f"No list entry named '{sel}' under '{key}'.")
                curr = matched
            elif isinstance(container, dict) and sel in container:
                curr = container[sel]
            else:
                raise KeyError(f"Selector '{sel}' not applicable on '{key}'.")
        else:
            if not isinstance(curr, dict) or seg not in curr:
                raise KeyError(f"Missing key '{seg}' in field path '{field_path}'.")
            curr = curr[seg]
    return curr


def set_structured_field(doc: Any, field_path: str, new_raw_value: str) -> tuple[Any, Any, Any]:
    """Return a deep-copied document with the targeted field updated plus (old_value, new_value)."""
    updated = copy.deepcopy(doc)
    segments = _split_field_path(field_path)
    if not segments:
        raise ValueError("field_path must not be empty.")

    curr = updated
    for seg in segments[:-1]:
        m = INDEXED_SEGMENT_RE.match(seg)
        if m:
            key, sel = m.group(1), m.group(2)
            container = curr[key]
            if isinstance(container, list) and sel.isdigit():
                curr = container[int(sel)]
            elif isinstance(container, list):
                curr = next(item for item in container if isinstance(item, dict) and str(item.get("name", "")) == sel)
            else:
                curr = container[sel]
        else:
            curr = curr[seg]

    last = segments[-1]
    m_last = INDEXED_SEGMENT_RE.match(last)
    if m_last:
        key, sel = m_last.group(1), m_last.group(2)
        container = curr[key]
        if isinstance(container, list) and sel.isdigit():
            idx = int(sel)
            old_val = container[idx]
            coerced = coerce_scalar(new_raw_value, old_val)
            container[idx] = coerced
        else:
            old_val = container[sel]
            coerced = coerce_scalar(new_raw_value, old_val)
            container[sel] = coerced
    else:
        if not isinstance(curr, dict) or last not in curr:
            raise KeyError(f"Target leaf field '{last}' does not exist; structural insertion forbidden.")
        old_val = curr[last]
        coerced = coerce_scalar(new_raw_value, old_val)
        curr[last] = coerced
    return updated, old_val, coerced


def validate_manifest_semantics(
    doc: Any, rel_path: str, *, repo_mode: str = "target_repo"
) -> StructuralCheckResult:
    """Validate structural schema and safe operational invariants for config/manifest files."""
    if not isinstance(doc, dict):
        return StructuralCheckResult(False, f"{rel_path}: root YAML/JSON object must be a mapping.")
    kind = str(doc.get("kind", ""))
    metadata = doc.get("metadata")
    spec = doc.get("spec")
    if repo_mode == "custom" and not (kind and isinstance(metadata, dict) and isinstance(spec, dict)):
        return StructuralCheckResult(
            True, f"{rel_path}: valid generic structured config mapping ({len(doc)} top-level keys).", parsed_value=doc
        )
    if not kind or not isinstance(metadata, dict) or not isinstance(spec, dict):
        return StructuralCheckResult(False, f"{rel_path}: missing required 'kind', 'metadata', or 'spec' block.")

    if kind == "DestinationRule":
        tp = spec.get("trafficPolicy", {})
        if isinstance(tp, dict):
            cp = tp.get("connectionPool", {})
            if isinstance(cp, dict):
                tcp = cp.get("tcp", {})
                http = cp.get("http", {})
                if isinstance(tcp, dict) and "maxConnections" in tcp:
                    val = tcp["maxConnections"]
                    if not isinstance(val, int) or isinstance(val, bool) or val <= 0:
                        return StructuralCheckResult(False, "maxConnections must be a positive integer.")
                if isinstance(http, dict) and "http1MaxPendingRequests" in http:
                    val = http["http1MaxPendingRequests"]
                    if not isinstance(val, int) or isinstance(val, bool) or val <= 0:
                        return StructuralCheckResult(False, "http1MaxPendingRequests must be a positive integer.")
                if isinstance(http, dict) and "http2MaxRequests" in http:
                    val = http["http2MaxRequests"]
                    if not isinstance(val, int) or isinstance(val, bool) or val <= 0:
                        return StructuralCheckResult(False, "http2MaxRequests must be a positive integer.")
    elif kind == "EnvoyFilter":
        tb = spec.get("token_bucket", {})
        if not isinstance(tb, dict) or not isinstance(tb.get("tokens_per_fill"), int) or tb["tokens_per_fill"] <= 0:
            return StructuralCheckResult(False, "EnvoyFilter requires positive integer token_bucket.tokens_per_fill.")
    elif kind == "VirtualService":
        routes = spec.get("http", [])
        if not isinstance(routes, list) or not routes:
            return StructuralCheckResult(False, "VirtualService requires non-empty 'spec.http' list.")
        retries = routes[0].get("retries", {})
        if isinstance(retries, dict) and "attempts" in retries:
            att = retries["attempts"]
            if not isinstance(att, int) or isinstance(att, bool) or att < 0:
                return StructuralCheckResult(False, "VirtualService retries.attempts must be a non-negative integer.")
    else:
        return StructuralCheckResult(False, f"Unsupported manifest kind '{kind}' in '{rel_path}'.")

    return StructuralCheckResult(True, f"{rel_path}: structural schema valid ({kind}).", parsed_value=doc)
