from __future__ import annotations

import subprocess
from types import SimpleNamespace

import yaml
from fastapi.testclient import TestClient

from cha_bagan.adapters.api import create_app
from cha_bagan.adapters.repo_sandbox import SandboxRepoManager
from cha_bagan.domain.code_patch import validate_patch_scope


def _create_broken_yaml_repo(root) -> None:
    (root / "manifests" / "destinationrules").mkdir(parents=True, exist_ok=True)
    (root / "tests").mkdir(parents=True, exist_ok=True)
    (root / "manifests" / "destinationrules" / "checkout-service.yaml").write_text(
        yaml.safe_dump(
            {
                "apiVersion": "networking.istio.io/v1beta1",
                "kind": "DestinationRule",
                "metadata": {"name": "checkout-service"},
                "spec": {
                    "host": "checkout-service",
                    "trafficPolicy": {
                        "connectionPool": {
                            "tcp": {"maxConnections": 0},
                            "http": {"http1MaxPendingRequests": 1024},
                        }
                    },
                },
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    (root / "tests" / "test_config.py").write_text(
        "import yaml\n"
        "from pathlib import Path\n"
        "def test_pool_positive():\n"
        "    doc = yaml.safe_load((Path(__file__).resolve().parents[1] / 'manifests/destinationrules/checkout-service.yaml').read_text())\n"
        "    assert doc['spec']['trafficPolicy']['connectionPool']['tcp']['maxConnections'] >= 100\n",
        encoding="utf-8",
    )


def _create_healthy_repo(root) -> None:
    (root / "app").mkdir(parents=True, exist_ok=True)
    (root / "tests").mkdir(parents=True, exist_ok=True)
    (root / "app" / "ok.py").write_text("def double(x: int) -> int:\n    return x * 2\n", encoding="utf-8")
    (root / "tests" / "test_ok.py").write_text(
        "from app.ok import double\ndef test_double():\n    assert double(4) == 8\n",
        encoding="utf-8",
    )


def _create_broken_python_git_repo(root) -> None:
    (root / "app").mkdir(parents=True, exist_ok=True)
    (root / "tests").mkdir(parents=True, exist_ok=True)
    (root / "app" / "__init__.py").write_text("", encoding="utf-8")
    (root / "app" / "calculator.py").write_text(
        "def add(a: int, b: int) -> int:\n"
        "    return a - b\n",
        encoding="utf-8",
    )
    (root / "tests" / "test_calc.py").write_text(
        "from app.calculator import add\n\n\n"
        "def test_add():\n"
        "    assert add(2, 3) == 5\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "init", "-b", "main"], cwd=str(root), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "repo-owner"], cwd=str(root), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "owner@example.com"], cwd=str(root), check=True, capture_output=True)
    subprocess.run(["git", "add", "."], cwd=str(root), check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "Initial calculator commit"], cwd=str(root), check=True, capture_output=True)


def _fake_python_fix_gemini_client():
    class FakeModels:
        def __init__(self) -> None:
            self.step = 0

        def generate_content(self, *, model: str, contents, config):
            self.step += 1
            if self.step == 1:
                return SimpleNamespace(
                    candidates=[SimpleNamespace(content=SimpleNamespace(role="model", parts=[]))],
                    function_calls=[
                        SimpleNamespace(id="c1", name="query_metrics", args={"limit": 10}),
                        SimpleNamespace(id="c2", name="query_logs", args={"limit": 10}),
                        SimpleNamespace(id="c3", name="list_repo_files", args={}),
                    ],
                    usage_metadata=SimpleNamespace(total_token_count=90),
                )
            if self.step == 2:
                return SimpleNamespace(
                    candidates=[SimpleNamespace(content=SimpleNamespace(role="model", parts=[]))],
                    function_calls=[
                        SimpleNamespace(id="c4", name="get_file_revision", args={"file_path": "app/calculator.py"}),
                        SimpleNamespace(id="c5", name="read_repo_file", args={"file_path": "app/calculator.py", "start_line": 1, "end_line": 30}),
                    ],
                    usage_metadata=SimpleNamespace(total_token_count=95),
                )
            if self.step == 3:
                head_sha = ""
                eids: list[str] = []
                for item in contents:
                    for p in getattr(item, "parts", None) or []:
                        fr = getattr(p, "function_response", None)
                        if not fr:
                            continue
                        resp = getattr(fr, "response", None) or {}
                        if fr.name == "get_file_revision":
                            head_sha = str(resp.get("data", {}).get("head_revision", ""))
                        for it in resp.get("items", []):
                            if isinstance(it, dict) and it.get("evidence_id"):
                                eids.append(it["evidence_id"])
                        if isinstance(resp.get("data"), dict) and resp["data"].get("file_path"):
                            eids.append(f"REPO:{resp['data']['file_path']}")
                return SimpleNamespace(
                    candidates=[SimpleNamespace(content=SimpleNamespace(role="model", parts=[]))],
                    function_calls=[
                        SimpleNamespace(
                            id="c6",
                            name="propose_code_patch",
                            args={
                                "file_path": "app/calculator.py",
                                "field_path": "source_snippet",
                                "expected_current_value": "return a - b",
                                "proposed_value": "return a + b",
                                "expected_revision": head_sha,
                                "evidence_ids": eids[:4],
                                "rationale": "Fix add() implementation from subtraction to addition.",
                                "symptom_service": "app/calculator.py",
                                "mechanism": "PYTHON_LOGIC_BUG",
                                "object_kind": "PythonModule",
                                "object_name": "app/calculator.py",
                            },
                        )
                    ],
                    usage_metadata=SimpleNamespace(total_token_count=110),
                )
            raise AssertionError("Unexpected extra Gemini call")

    return SimpleNamespace(models=FakeModels())


def test_custom_repo_healthy_via_env_and_security_boundaries(tmp_path, monkeypatch) -> None:
    healthy_dir = tmp_path / "healthy_repo"
    _create_healthy_repo(healthy_dir)
    monkeypatch.setenv("CHA_BAGAN_SANDBOX_DIR", str(tmp_path / "sim_repos"))
    monkeypatch.setenv("TARGET_REPO_PATH", str(healthy_dir))
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("SMTP_HOST", raising=False)

    app = create_app(f"sqlite:///{(tmp_path / 'healthy.db').as_posix()}", seed=False, autonomous=False)
    client = TestClient(app)

    res = client.post("/api/v1/repos/scan", json={}).json()
    assert res["success"] is True
    assert res["data"]["healthy"] is True
    assert res["data"]["scan"]["finding_count"] == 0
    assert res["data"]["detected_incidents"] == []

    # Guardrails apply in custom repo mode and self-mounting backend is rejected
    assert validate_patch_scope("tests/test_ok.py", repo_mode="custom").allowed is False
    assert validate_patch_scope(".env", repo_mode="custom").allowed is False
    assert validate_patch_scope("../secret.py", repo_mode="custom").allowed is False

    missing_res = client.post("/api/v1/repos/scan", json={"repo_path_or_url": str(tmp_path / "does_not_exist")})
    assert missing_res.status_code == 404

    from pathlib import Path
    backend_dir = Path(__file__).resolve().parents[1]
    self_res = client.post("/api/v1/repos/scan", json={"repo_path_or_url": str(backend_dir)})
    assert self_res.status_code == 422


def test_custom_repo_yaml_config_all_levels_l0_to_l3(tmp_path, monkeypatch) -> None:
    repo_dir = tmp_path / "broken_yaml_repo"
    _create_broken_yaml_repo(repo_dir)
    monkeypatch.setenv("CHA_BAGAN_SANDBOX_DIR", str(tmp_path / "sim_repos"))
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("SMTP_HOST", raising=False)

    app = create_app(f"sqlite:///{(tmp_path / 'levels.db').as_posix()}", seed=False, autonomous=False)
    client = TestClient(app)
    client.post("/api/v1/autonomous/config", json={"enabled": False})

    # L0: detects config/pytest failure, blocks execution
    r_l0 = client.post("/api/v1/repos/scan", json={"repo_path_or_url": str(repo_dir), "autonomy": "L0"}).json()["data"]
    assert r_l0["healthy"] is False
    assert r_l0["incident"]["status"] == "DETECTED"

    # L1: proposes fix & waits for approval
    r_l1 = client.post("/api/v1/repos/scan", json={"repo_path_or_url": str(repo_dir), "autonomy": "L1"}).json()["data"]
    assert r_l1["incident"]["status"] == "AWAITING_APPROVAL"

    # L2: waits for approval, then human approves -> local git merge + re-scan verifies recovery
    r_l2 = client.post("/api/v1/repos/scan", json={"repo_path_or_url": str(repo_dir), "autonomy": "L2"}).json()["data"]
    inc_l2 = r_l2["incident"]
    assert inc_l2["status"] == "AWAITING_APPROVAL"
    client.post(f"/api/v1/incidents/{inc_l2['id']}/approvals", json={"decision": "approve", "actor": "ops-lead"})
    app.state.orchestrator.run_once(emit_baseline=False, force_inject=False, skip_simulator=True)
    detail_l2 = client.get(f"/api/v1/incidents/{inc_l2['id']}").json()["data"]
    assert detail_l2["status"] == "VERIFYING"
    assert detail_l2["verification"]["recovered"] is True

    # L3: auto-validates YAML config, merges via local Git, re-scans pytest -> recovered automatically
    r_l3 = client.post("/api/v1/repos/scan", json={"repo_path_or_url": str(repo_dir), "autonomy": "L3"}).json()["data"]
    assert r_l3["incident"]["status"] == "VERIFYING"
    assert r_l3["incident"]["verification"]["recovered"] is True
    mgr = SandboxRepoManager()
    assert mgr.scan_repository_issues(r_l3["run_id"])["healthy"] is True

    # Original caller repository must remain untouched
    orig_doc = yaml.safe_load((repo_dir / "manifests/destinationrules/checkout-service.yaml").read_text(encoding="utf-8"))
    assert orig_doc["spec"]["trafficPolicy"]["connectionPool"]["tcp"]["maxConnections"] == 0


def test_custom_python_repo_l3_requires_approval_then_fixes_and_recovers(tmp_path, monkeypatch) -> None:
    py_repo = tmp_path / "broken_py_repo"
    _create_broken_python_git_repo(py_repo)
    orig_head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(py_repo), check=True, capture_output=True, text=True).stdout.strip()

    monkeypatch.setenv("CHA_BAGAN_SANDBOX_DIR", str(tmp_path / "sim_repos"))
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("SMTP_HOST", raising=False)

    fake_client = _fake_python_fix_gemini_client()
    app = create_app(f"sqlite:///{(tmp_path / 'py_fix.db').as_posix()}", seed=False, gemini_client=fake_client, autonomous=False)
    client = TestClient(app)
    client.post("/api/v1/autonomous/config", json={"enabled": False})

    # Even at L3, Python source fixes hold at AWAITING_APPROVAL after passing candidate pytest validation
    scan_res = client.post("/api/v1/repos/scan", json={"repo_path_or_url": str(py_repo), "autonomy": "L3"}).json()["data"]
    assert scan_res["healthy"] is False
    inc = scan_res["incident"]
    assert inc["status"] == "AWAITING_APPROVAL"
    assert app.state.store.get_latest_plan(inc["id"]).requires_approval is True

    # Human approves -> merges fix into sandbox Git repo -> re-scan passes pytest -> VERIFYING & recovered
    client.post(f"/api/v1/incidents/{inc['id']}/approvals", json={"decision": "approve", "actor": "senior-eng"})
    app.state.orchestrator.run_once(emit_baseline=False, force_inject=False, skip_simulator=True)
    detail = client.get(f"/api/v1/incidents/{inc['id']}").json()["data"]
    assert detail["status"] == "VERIFYING"
    assert detail["verification"]["recovered"] is True

    mgr = SandboxRepoManager()
    assert mgr.scan_repository_issues(scan_res["run_id"])["healthy"] is True
    assert mgr.head_revision(scan_res["run_id"]) != orig_head

    # Original git repo stays clean & unmodified
    assert subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(py_repo), check=True, capture_output=True, text=True).stdout.strip() == orig_head
    assert "return a - b" in (py_repo / "app" / "calculator.py").read_text(encoding="utf-8")


def test_custom_node_workspace_scan_and_ts_js_approval_gate(tmp_path, monkeypatch) -> None:
    """Verify JS/TS test scanning, protected test file guardrails, human-gated source fix at L3, and post-merge recovery."""
    import json
    import shutil

    if not shutil.which("npm"):
        return

    node_repo = tmp_path / "node_workspace_repo"
    (node_repo / "server" / "src" / "tests").mkdir(parents=True, exist_ok=True)
    (node_repo / "package.json").write_text(json.dumps({"name": "ws-root", "private": True, "workspaces": ["server"]}), encoding="utf-8")
    (node_repo / "server" / "package.json").write_text(
        json.dumps({"name": "ws-server", "type": "module", "scripts": {"test": "node --test src/tests/sum.test.mjs"}}),
        encoding="utf-8",
    )
    # Create empty node_modules marker so offline test skips network npm install cleanly
    (node_repo / "node_modules").mkdir(exist_ok=True)
    (node_repo / "server" / "src" / "math.mjs").write_text("export function sum(a, b) {\n  return a - b;\n}\n", encoding="utf-8")
    (node_repo / "server" / "src" / "tests" / "sum.test.mjs").write_text(
        "import test from 'node:test';\n"
        "import assert from 'node:assert/strict';\n"
        "import { sum } from '../math.mjs';\n"
        "test('sum adds', () => { assert.equal(sum(2, 3), 5); });\n",
        encoding="utf-8",
    )

    assert validate_patch_scope("server/src/math.mjs", repo_mode="custom").allowed is True
    assert validate_patch_scope("server/src/app.ts", repo_mode="custom").requires_human_approval is True
    assert validate_patch_scope("server/src/tests/sum.test.mjs", repo_mode="custom").allowed is False
    assert validate_patch_scope("server/src/auth.spec.ts", repo_mode="custom").allowed is False

    class FakeJsModels:
        def __init__(self) -> None:
            self.step = 0

        def generate_content(self, *, model: str, contents, config):
            self.step += 1
            if self.step == 1:
                return SimpleNamespace(
                    candidates=[SimpleNamespace(content=SimpleNamespace(role="model", parts=[]))],
                    function_calls=[
                        SimpleNamespace(id="n1", name="query_logs", args={"limit": 10}),
                        SimpleNamespace(id="n2", name="list_repo_files", args={}),
                        SimpleNamespace(id="n3", name="get_file_revision", args={"file_path": "server/src/math.mjs"}),
                        SimpleNamespace(id="n4", name="read_repo_file", args={"file_path": "server/src/math.mjs", "start_line": 1, "end_line": 20}),
                    ],
                    usage_metadata=SimpleNamespace(total_token_count=80),
                )
            head_sha = ""
            eids: list[str] = []
            for item in contents:
                for p in getattr(item, "parts", None) or []:
                    fr = getattr(p, "function_response", None)
                    if not fr:
                        continue
                    resp = getattr(fr, "response", None) or {}
                    if fr.name == "get_file_revision":
                        head_sha = str(resp.get("data", {}).get("head_revision", ""))
                    for it in resp.get("items", []):
                        if isinstance(it, dict) and it.get("evidence_id"):
                            eids.append(it["evidence_id"])
                    if isinstance(resp.get("data"), dict) and resp["data"].get("file_path"):
                        eids.append(f"REPO:{resp['data']['file_path']}")
            return SimpleNamespace(
                candidates=[SimpleNamespace(content=SimpleNamespace(role="model", parts=[]))],
                function_calls=[
                    SimpleNamespace(
                        id="n5",
                        name="propose_code_patch",
                        args={
                            "file_path": "server/src/math.mjs",
                            "field_path": "source_snippet",
                            "expected_current_value": "return a - b;",
                            "proposed_value": "return a + b;",
                            "expected_revision": head_sha,
                            "evidence_ids": eids[:4],
                            "rationale": "Fix sum() arithmetic in server/src/math.mjs.",
                            "symptom_service": "server/src/math.mjs",
                            "mechanism": "JS_TEST_FAIL",
                            "object_kind": "SourceModule",
                            "object_name": "server/src/math.mjs",
                        },
                    )
                ],
                usage_metadata=SimpleNamespace(total_token_count=90),
            )

    monkeypatch.setenv("CHA_BAGAN_SANDBOX_DIR", str(tmp_path / "sim_repos"))
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("SMTP_HOST", raising=False)
    app = create_app(
        f"sqlite:///{(tmp_path / 'node_ws.db').as_posix()}",
        seed=False,
        gemini_client=SimpleNamespace(models=FakeJsModels()),
        autonomous=False,
    )
    client = TestClient(app)
    client.post("/api/v1/autonomous/config", json={"enabled": False})

    scan_res = client.post("/api/v1/repos/scan", json={"repo_path_or_url": str(node_repo), "autonomy": "L3"}).json()["data"]
    assert scan_res["healthy"] is False
    assert "failed" in scan_res["scan"]["node_test_status"]
    inc = scan_res["incident"]
    assert inc["status"] == "AWAITING_APPROVAL"

    client.post(f"/api/v1/incidents/{inc['id']}/approvals", json={"decision": "approve", "actor": "js-lead"})
    app.state.orchestrator.run_once(emit_baseline=False, force_inject=False, skip_simulator=True)
    detail = client.get(f"/api/v1/incidents/{inc['id']}").json()["data"]
    assert detail["status"] == "VERIFYING"
    assert detail["verification"]["recovered"] is True
    assert SandboxRepoManager().scan_repository_issues(scan_res["run_id"])["healthy"] is True
