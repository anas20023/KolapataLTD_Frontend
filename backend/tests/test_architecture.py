from __future__ import annotations

import ast
from pathlib import Path

FORBIDDEN_PREFIXES = (
    "cha_bagan.adapters",
    "fastapi",
    "sqlalchemy",
    "alembic",
    "psycopg",
    "httpx",
    "openai",
    "anthropic",
    "google",
    "opentelemetry",
    "git",
    "kubernetes",
)


def test_domain_has_no_forbidden_imports() -> None:
    domain_dir = Path(__file__).resolve().parents[1] / "src" / "cha_bagan" / "domain"
    for py_file in domain_dir.rglob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith(FORBIDDEN_PREFIXES), (
                        f"{py_file.name} imports forbidden module {alias.name}"
                    )
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith(FORBIDDEN_PREFIXES), (
                    f"{py_file.name} imports from forbidden module {node.module}"
                )
