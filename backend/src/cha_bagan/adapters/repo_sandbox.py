from __future__ import annotations

import ast
import json
import os
import re
import shutil
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any

import yaml

from cha_bagan.domain.code_patch import (
    CodePatchProposal,
    apply_bounded_source_snippet,
    normalize_repo_relative_path,
    read_structured_field,
    set_structured_field,
    validate_manifest_semantics,
    validate_patch_scope,
)

BACKEND_ROOT_DIR = Path(__file__).resolve().parents[3]
DEFAULT_TARGET_REPO_DIR = BACKEND_ROOT_DIR / "target_repo"
DEFAULT_SANDBOX_BASE_DIR = BACKEND_ROOT_DIR / ".sim_repos"
SHA_RE = re.compile(r"^[0-9a-fA-F]{7,40}$")
IGNORED_SCAN_PARTS = frozenset(
    {".git", "__pycache__", ".pytest_cache", ".venv", "venv", "node_modules", ".ruff_cache", ".next", "dist"}
)
TS_JS_EXTENSIONS = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs")


def _sandbox_root() -> Path:
    custom = os.getenv("CHA_BAGAN_SANDBOX_DIR", "").strip()
    return Path(custom) if custom else DEFAULT_SANDBOX_BASE_DIR


def default_custom_repo_source() -> str | None:
    """Return optional TARGET_REPO_PATH configured in environment."""
    raw = os.getenv("TARGET_REPO_PATH", "").strip()
    return raw or None


def _find_ruff_exe() -> str | None:
    exe_dir = Path(sys.executable).parent
    for cand in (exe_dir / "ruff.exe", exe_dir / "ruff"):
        if cand.exists():
            return str(cand)
    return shutil.which("ruff")


def _run_git(cwd: Path, args: list[str], *, timeout: int = 15) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        check=False,
        timeout=timeout,
    )


def _resolve_field_path(doc: Any, field_path: str) -> str:
    try:
        read_structured_field(doc, field_path)
        return field_path
    except (KeyError, IndexError):
        if not field_path.startswith(("spec.", "metadata.")):
            alt = f"spec.{field_path}"
            read_structured_field(doc, alt)
            return alt
        raise


def resolve_manifest_rel_path(object_kind: str, object_name: str, existing_files: list[str] | None = None) -> str | None:
    """Map an object kind/name to the corresponding manifest path in target_repo."""
    clean_name = object_name.strip().lower()
    if clean_name.endswith("-canary"):
        clean_name = clean_name.removesuffix("-canary")
    if "/" in clean_name:
        clean_name = clean_name.split("/")[-1].removesuffix(".yaml").removesuffix(".yml")

    candidates = [
        f"manifests/destinationrules/{clean_name}.yaml",
        f"manifests/envoyfilters/{clean_name}.yaml",
        f"manifests/virtualservices/{clean_name}.yaml",
    ]
    if existing_files is not None:
        existing_set = set(existing_files)
        for c in candidates:
            if c in existing_set:
                return c
    kind_l = object_kind.lower()
    if "envoy" in kind_l:
        return f"manifests/envoyfilters/{clean_name}.yaml"
    if "virtual" in kind_l:
        return f"manifests/virtualservices/{clean_name}.yaml"
    if "destination" in kind_l or "ledger" in clean_name or "kyc" in clean_name or "fx-rates" in clean_name:
        return f"manifests/destinationrules/{clean_name}.yaml"
    return None


class SandboxRepoManager:
    """Manages isolated per-run Git repositories, candidate clones, and 3-stage validation."""

    def __init__(self, *, target_repo_dir: Path | None = None, sandbox_base: Path | None = None) -> None:
        self.target_repo_dir = target_repo_dir or DEFAULT_TARGET_REPO_DIR
        self.sandbox_base = sandbox_base or _sandbox_root()

    def run_dir(self, run_id: str) -> Path:
        safe_id = re.sub(r"[^A-Za-z0-9_.-]", "_", run_id)
        return self.sandbox_base / safe_id

    def deployed_dir(self, run_id: str) -> Path:
        return self.run_dir(run_id) / "deployed"

    def repo_exists(self, run_id: str) -> bool:
        d = self.deployed_dir(run_id)
        return d.exists() and (d / ".git").exists()

    def init_run_repo(
        self,
        run_id: str,
        *,
        fault_commits: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Clone baseline target_repo into isolated run_id/deployed and apply faulty Git commits."""
        rdir = self.run_dir(run_id)
        dep = self.deployed_dir(run_id)
        if rdir.exists():
            shutil.rmtree(rdir, ignore_errors=True)
        rdir.mkdir(parents=True, exist_ok=True)
        shutil.copytree(self.target_repo_dir, dep, ignore=shutil.ignore_patterns(".git", "__pycache__", ".pytest_cache"))

        _run_git(dep, ["init", "-b", "main"])
        _run_git(dep, ["config", "user.name", "kolapata-ci"])
        _run_git(dep, ["config", "user.email", "ci@kolapata.internal"])
        _run_git(dep, ["add", "."])
        _run_git(dep, ["commit", "-m", "Initialize healthy Kolapata Pay baseline manifests"])
        base_sha = _run_git(dep, ["rev-parse", "HEAD"]).stdout.strip()

        applied_commits: list[dict[str, Any]] = []
        existing = self.list_repo_files(run_id)
        for fc in fault_commits or []:
            rel = normalize_repo_relative_path(str(fc.get("file_path") or "")) or resolve_manifest_rel_path(
                str(fc.get("object_kind", "")), str(fc.get("object_name", "")), existing
            )
            if not rel or not (dep / rel).exists():
                continue
            fpath = dep / rel
            doc = yaml.safe_load(fpath.read_text(encoding="utf-8"))
            resolved_field = _resolve_field_path(doc, str(fc["field_path"]))
            updated_doc, old_v, new_v = set_structured_field(doc, resolved_field, str(fc["new_value"]))
            fpath.write_text(yaml.safe_dump(updated_doc, sort_keys=False), encoding="utf-8")

            author_name = str(fc.get("author") or "sre-deployer")
            _run_git(dep, ["config", "user.name", author_name])
            _run_git(dep, ["add", rel])
            msg = str(fc.get("message") or f"Update {rel} {resolved_field} to {new_v}")
            _run_git(dep, ["commit", "-m", msg])
            sha = _run_git(dep, ["rev-parse", "HEAD"]).stdout.strip()
            applied_commits.append(
                {
                    "sha": sha,
                    "short_sha": sha[:7],
                    "alias_sha": str(fc.get("alias_sha") or sha[:7]),
                    "file_path": rel,
                    "field_path": resolved_field,
                    "previous_value": str(old_v),
                    "current_value": str(new_v),
                    "message": msg,
                    "author": author_name,
                }
            )

        _run_git(dep, ["config", "user.name", "kolapata-ci"])
        head_sha = _run_git(dep, ["rev-parse", "HEAD"]).stdout.strip()
        self._write_meta(run_id, {"repo_mode": "target_repo", "source": str(self.target_repo_dir)})
        return {
            "run_id": run_id,
            "deployed_dir": str(dep),
            "baseline_sha": base_sha,
            "head_sha": head_sha,
            "short_head_sha": head_sha[:7],
            "fault_commits": applied_commits,
        }

    def _meta_path(self, run_id: str) -> Path:
        return self.run_dir(run_id) / ".cha_bagan_meta.json"

    def _write_meta(self, run_id: str, meta: dict[str, Any]) -> None:
        self._meta_path(run_id).write_text(json.dumps(meta, indent=2), encoding="utf-8")

    def repo_meta(self, run_id: str) -> dict[str, Any]:
        p = self._meta_path(run_id)
        if not p.exists():
            return {"repo_mode": "target_repo"}
        try:
            return dict(json.loads(p.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            return {"repo_mode": "target_repo"}

    def _repo_mode(self, run_id: str) -> str:
        return str(self.repo_meta(run_id).get("repo_mode", "target_repo"))

    def init_custom_repo(
        self,
        run_id: str,
        source: str,
        *,
        branch: str | None = None,
    ) -> dict[str, Any]:
        """Clone or safely copy an external local/Git repository into an isolated run workspace."""
        clean_src = (source or "").strip()
        if not clean_src or any(ord(c) < 32 for c in clean_src):
            raise ValueError("Invalid custom repository path or URL.")

        is_url = clean_src.startswith(("https://", "http://", "file://", "ssh://", "git@"))
        rdir = self.run_dir(run_id)
        dep = self.deployed_dir(run_id)
        if rdir.exists():
            shutil.rmtree(rdir, ignore_errors=True)
        rdir.mkdir(parents=True, exist_ok=True)

        if is_url:
            clone_args = ["clone", "--depth", "10"]
            if branch and branch.strip():
                clone_args.extend(["--branch", branch.strip()])
            clone_args.extend([clean_src, str(dep)])
            proc = _run_git(rdir, clone_args, timeout=45)
            if proc.returncode != 0:
                raise ValueError(f"Failed to clone repository '{clean_src}': {proc.stderr.strip()[:300]}")
        else:
            src_path = Path(clean_src).expanduser().resolve()
            if not src_path.exists() or not src_path.is_dir():
                raise FileNotFoundError(f"Custom repository directory does not exist: '{clean_src}'.")
            backend_resolved = BACKEND_ROOT_DIR.resolve()
            if src_path == backend_resolved or (backend_resolved / "src" / "cha_bagan").resolve() in src_path.parents:
                raise ValueError("Refusing to mount CHA-BAGAN's own backend source directory as target repo.")
            if (src_path / ".git").exists():
                clone_args = ["clone", "--no-hardlinks"]
                if branch and branch.strip():
                    clone_args.extend(["--branch", branch.strip()])
                clone_args.extend([str(src_path), str(dep)])
                proc = _run_git(rdir, clone_args, timeout=30)
                if proc.returncode != 0:
                    shutil.rmtree(dep, ignore_errors=True)
                    shutil.copytree(src_path, dep, ignore=shutil.ignore_patterns(*IGNORED_SCAN_PARTS))
                    _run_git(dep, ["init", "-b", "main"])
            else:
                shutil.copytree(src_path, dep, ignore=shutil.ignore_patterns(*IGNORED_SCAN_PARTS))
                _run_git(dep, ["init", "-b", "main"])

        _run_git(dep, ["config", "user.name", "kolapata-scanner"])
        _run_git(dep, ["config", "user.email", "scanner@kolapata.internal"])
        # Ensure clean baseline commit if cloned without commits or copied from working dir
        has_head = _run_git(dep, ["rev-parse", "--verify", "HEAD"]).returncode == 0
        if not has_head:
            _run_git(dep, ["add", "."])
            _run_git(dep, ["commit", "-m", "Import custom repository baseline snapshot"])
        # Normalize default branch to main when cloning remote/other branch names
        cur_branch = _run_git(dep, ["rev-parse", "--abbrev-ref", "HEAD"]).stdout.strip()
        if cur_branch and cur_branch != "main" and cur_branch != "HEAD":
            _run_git(dep, ["branch", "-M", "main"])

        head_sha = self.head_revision(run_id)
        node_install = self._ensure_node_dependencies(dep)
        self._write_meta(
            run_id,
            {
                "repo_mode": "custom",
                "source": clean_src,
                "baseline_sha": head_sha,
                "node_install": node_install,
            },
        )
        return {
            "run_id": run_id,
            "repo_mode": "custom",
            "source": clean_src,
            "deployed_dir": str(dep),
            "head_sha": head_sha,
            "short_head_sha": head_sha[:7],
            "node_install": node_install,
        }

    def _ensure_node_dependencies(self, dep: Path) -> dict[str, Any]:
        """Install JS/TS dependencies into isolated sandbox if package.json exists and npm is available."""
        root_pkg = dep / "package.json"
        if not root_pkg.exists():
            return {"present": False}
        excl = dep / ".git" / "info" / "exclude"
        if excl.parent.exists():
            existing_excl = excl.read_text(encoding="utf-8") if excl.exists() else ""
            if "node_modules/" not in existing_excl:
                excl.write_text(existing_excl.rstrip() + "\nnode_modules/\n.next/\ndist/\n", encoding="utf-8")
        if (dep / "node_modules").exists():
            return {"present": True, "installed": True, "cached": True}
        npm_exe = shutil.which("npm")
        if not npm_exe:
            return {"present": True, "installed": False, "reason": "npm binary not found in PATH"}
        cmd = (
            [npm_exe, "ci", "--ignore-scripts", "--no-audit", "--no-fund"]
            if (dep / "package-lock.json").exists()
            else [npm_exe, "install", "--ignore-scripts", "--no-audit", "--no-fund"]
        )
        proc = subprocess.run(cmd, cwd=str(dep), capture_output=True, text=True, check=False, timeout=180)
        if proc.returncode != 0 and cmd[1] == "ci":
            proc = subprocess.run(
                [npm_exe, "install", "--ignore-scripts", "--no-audit", "--no-fund"],
                cwd=str(dep),
                capture_output=True,
                text=True,
                check=False,
                timeout=180,
            )
        return {
            "present": True,
            "installed": proc.returncode == 0,
            "error": (proc.stderr or proc.stdout).strip()[:400] if proc.returncode != 0 else "",
        }

    def _link_candidate_node_modules(self, dep: Path, cand_dir: Path) -> list[Path]:
        """Create read-only directory links for node_modules so candidate clones run tsc/eslint without full copy."""
        links: list[Path] = []
        for nm in sorted(dep.glob("node_modules")) + sorted(dep.glob("*/node_modules")):
            if not nm.is_dir():
                continue
            rel = nm.relative_to(dep)
            dst = cand_dir / rel
            if dst.exists():
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            if os.name == "nt":
                proc = subprocess.run(
                    ["cmd", "/c", "mklink", "/J", str(dst), str(nm)],
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=10,
                )
                if proc.returncode == 0:
                    links.append(dst)
            else:
                os.symlink(str(nm), str(dst), target_is_directory=True)
                links.append(dst)
        return links

    def _unlink_candidate_links(self, links: list[Path]) -> None:
        for ln in links:
            try:
                if os.name == "nt":
                    if ln.exists():
                        os.rmdir(ln)
                elif ln.is_symlink():
                    ln.unlink()
            except OSError:
                pass

    def _find_node_bin(self, pkg_dir: Path, repo_dir: Path, tool: str) -> str | None:
        names = [f"{tool}.cmd", tool] if os.name == "nt" else [tool]
        for base in (pkg_dir, repo_dir):
            for n in names:
                cand = base / "node_modules" / ".bin" / n
                if cand.exists():
                    return str(cand)
        return None

    def _scan_node_workspace(self, repo_dir: Path, findings: list[dict[str, Any]]) -> dict[str, Any]:
        """Run TypeScript compiler (tsc), ESLint, and JS/TS test runner when configured."""
        pkg_dirs: list[Path] = []
        if (repo_dir / "package.json").exists():
            pkg_dirs.append(repo_dir)
        for child in sorted(repo_dir.iterdir()):
            if child.is_dir() and child.name not in IGNORED_SCAN_PARTS and (child / "package.json").exists():
                pkg_dirs.append(child)
        if not pkg_dirs:
            return {"present": False, "node_test_status": "not_present"}

        tsc_ran = False
        eslint_ran = False
        test_statuses: list[str] = []
        npm_exe = shutil.which("npm")
        ts_diag_re = re.compile(r"^(.+?)\((\d+),(\d+)\):\s+error\s+(TS\d+):\s+(.+)$")

        for pkg in pkg_dirs:
            pkg_rel = "" if pkg == repo_dir else pkg.relative_to(repo_dir).as_posix()
            # 1. TypeScript check
            if (pkg / "tsconfig.json").exists():
                tsc_bin = self._find_node_bin(pkg, repo_dir, "tsc")
                if tsc_bin:
                    tsc_ran = True
                    tproc = subprocess.run(
                        [tsc_bin, "--noEmit", "--pretty", "false"],
                        cwd=str(pkg),
                        capture_output=True,
                        text=True,
                        check=False,
                        timeout=60,
                    )
                    if tproc.returncode != 0:
                        combined = (tproc.stdout or "") + "\n" + (tproc.stderr or "")
                        parsed_any = False
                        for line in combined.splitlines():
                            m = ts_diag_re.match(line.strip())
                            if m:
                                parsed_any = True
                                raw_fp = m.group(1).replace("\\", "/")
                                rel_fp = (
                                    f"{pkg_rel}/{raw_fp}".lstrip("/")
                                    if pkg_rel and not raw_fp.startswith(f"{pkg_rel}/")
                                    else raw_fp
                                )
                                findings.append(
                                    {
                                        "kind": "lint_error",
                                        "file_path": rel_fp,
                                        "line": int(m.group(2)),
                                        "code": m.group(4),
                                        "message": f"{rel_fp}:{m.group(2)} [{m.group(4)}] {m.group(5)}",
                                    }
                                )
                        if not parsed_any:
                            findings.append(
                                {
                                    "kind": "lint_error",
                                    "file_path": f"{pkg_rel}/tsconfig.json".lstrip("/"),
                                    "line": 1,
                                    "code": "TSC_ERROR",
                                    "message": f"TypeScript check failed in {pkg_rel or '.'}: {combined.strip()[:260]}",
                                }
                            )

            # 2. ESLint check
            has_eslint_cfg = any(
                (pkg / fn).exists()
                for fn in ("eslint.config.mjs", "eslint.config.js", "eslint.config.ts", ".eslintrc.json", ".eslintrc.js")
            )
            if has_eslint_cfg:
                eslint_bin = self._find_node_bin(pkg, repo_dir, "eslint")
                if eslint_bin:
                    eslint_ran = True
                    eproc = subprocess.run(
                        [eslint_bin, "--format", "json", "."],
                        cwd=str(pkg),
                        capture_output=True,
                        text=True,
                        check=False,
                        timeout=60,
                    )
                    if eproc.stdout.strip():
                        try:
                            erows = json.loads(eproc.stdout)
                        except ValueError:
                            erows = []
                        for er in erows if isinstance(erows, list) else []:
                            fpath = str(er.get("filePath", ""))
                            try:
                                rel_fp = Path(fpath).resolve().relative_to(repo_dir.resolve()).as_posix()
                            except ValueError:
                                rel_fp = fpath.replace("\\", "/")
                            for msg in er.get("messages", [])[:15]:
                                if int(msg.get("severity", 0)) < 2:
                                    continue
                                rule = str(msg.get("ruleId") or "ESLINT")
                                line_n = int(msg.get("line") or 1)
                                findings.append(
                                    {
                                        "kind": "lint_error",
                                        "file_path": rel_fp,
                                        "line": line_n,
                                        "code": rule,
                                        "message": f"{rel_fp}:{line_n} [{rule}] {msg.get('message', '')}",
                                    }
                                )

            # 3. Package test suite (skip root aggregator if subpackages run individually)
            if pkg != repo_dir and npm_exe:
                try:
                    pkg_json = json.loads((pkg / "package.json").read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    pkg_json = {}
                test_cmd_str = str((pkg_json.get("scripts") or {}).get("test", "")).strip()
                if test_cmd_str and "no test specified" not in test_cmd_str.lower():
                    env = {**os.environ, "CI": "true", "FORCE_COLOR": "0"}
                    pproc = subprocess.run(
                        [npm_exe, "test"],
                        cwd=str(pkg),
                        env=env,
                        capture_output=True,
                        text=True,
                        check=False,
                        timeout=30,
                    )
                    out_txt = ((pproc.stdout or "") + "\n" + (pproc.stderr or "")).strip()[:2000]
                    if pproc.returncode == 0:
                        test_statuses.append(f"{pkg_rel or '.'}:passed")
                    else:
                        test_statuses.append(f"{pkg_rel or '.'}:failed(rc={pproc.returncode})")
                        findings.append(
                            {
                                "kind": "test_failure",
                                "file_path": f"{pkg_rel}/package.json".lstrip("/"),
                                "line": 1,
                                "code": "NPM_TEST_FAIL",
                                "message": f"JS/TS test suite failed in {pkg_rel or '.'} (rc={pproc.returncode}): {out_txt.splitlines()[-1] if out_txt else 'failed'}",
                                "output": out_txt,
                            }
                        )

        return {
            "present": True,
            "packages": len(pkg_dirs),
            "tsc_ran": tsc_ran,
            "eslint_ran": eslint_ran,
            "node_test_status": ", ".join(test_statuses) if test_statuses else "not_present",
        }

    def _scan_directory(self, repo_dir: Path, *, repo_mode: str) -> dict[str, Any]:
        """Scan YAML/JSON configs, Python syntax/ruff lint, and pytest tests inside an isolated repo dir."""
        findings: list[dict[str, Any]] = []
        scanned_configs = 0
        scanned_py = 0
        scanned_ts_js = 0
        py_files: list[Path] = []
        has_tests = False

        for p in sorted(repo_dir.rglob("*")):
            if not p.is_file():
                continue
            rel_parts = p.relative_to(repo_dir).parts
            if any(part in IGNORED_SCAN_PARTS for part in rel_parts):
                continue
            rel = p.relative_to(repo_dir).as_posix()
            low = rel.lower()
            if (low.startswith(("tests/", "test/", "test_")) or "/test_" in low) and low.endswith(".py"):
                has_tests = True
            if low.endswith(TS_JS_EXTENSIONS):
                scanned_ts_js += 1
            if low.endswith(".py"):
                scanned_py += 1
                py_files.append(p)
                try:
                    ast.parse(p.read_text(encoding="utf-8"))
                except SyntaxError as exc:
                    findings.append(
                        {
                            "kind": "lint_error",
                            "file_path": rel,
                            "line": int(exc.lineno or 1),
                            "code": "SYNTAX",
                            "message": f"Python SyntaxError in {rel}:{exc.lineno}: {exc.msg}",
                        }
                    )
            elif low.endswith((".yaml", ".yml", ".json")) and not low.endswith("-lock.json"):
                scanned_configs += 1
                try:
                    raw_text = p.read_text(encoding="utf-8")
                    doc = json.loads(raw_text) if low.endswith(".json") else yaml.safe_load(raw_text)
                except (yaml.YAMLError, json.JSONDecodeError, ValueError) as exc:
                    findings.append(
                        {
                            "kind": "config_error",
                            "file_path": rel,
                            "line": 1,
                            "code": "PARSE_ERROR",
                            "message": f"Malformed config file {rel}: {str(exc)[:220]}",
                        }
                    )
                    continue
                if repo_mode == "custom" and doc is None:
                    findings.append(
                        {
                            "kind": "config_error",
                            "file_path": rel,
                            "line": 1,
                            "code": "EMPTY_CONFIG",
                            "message": f"Empty or null configuration document in {rel}.",
                        }
                    )
                    continue
                sem = validate_manifest_semantics(doc, rel, repo_mode=repo_mode)
                if not sem.passed:
                    findings.append(
                        {
                            "kind": "config_error",
                            "file_path": rel,
                            "line": 1,
                            "code": "SCHEMA_ERROR",
                            "message": sem.reason,
                        }
                    )

        # Run ruff if available on non-syntax-broken Python repos
        ruff_exe = _find_ruff_exe()
        if ruff_exe and py_files and not any(f["code"] == "SYNTAX" for f in findings):
            has_own_ruff_cfg = any(
                (repo_dir / cfg_name).exists() for cfg_name in ("pyproject.toml", "ruff.toml", ".ruff.toml")
            )
            ruff_cmd = (
                [ruff_exe, "check", "--output-format=json", "."]
                if has_own_ruff_cfg
                else [ruff_exe, "check", "--isolated", "--select", "E4,E7,E9,F,B", "--output-format=json", "."]
            )
            rproc = subprocess.run(
                ruff_cmd,
                cwd=str(repo_dir),
                capture_output=True,
                text=True,
                check=False,
                timeout=20,
            )
            if rproc.stdout.strip():
                try:
                    lint_items = json.loads(rproc.stdout)
                except ValueError:
                    lint_items = []
                for li in lint_items[:25]:
                    fn = str(li.get("filename", ""))
                    try:
                        rel_fn = Path(fn).resolve().relative_to(repo_dir.resolve()).as_posix()
                    except ValueError:
                        rel_fn = fn.replace("\\", "/")
                    findings.append(
                        {
                            "kind": "lint_error",
                            "file_path": rel_fn,
                            "line": int((li.get("location") or {}).get("row", 1)),
                            "code": str(li.get("code") or "RUFF"),
                            "message": f"{rel_fn}:{(li.get('location') or {}).get('row', 1)} [{li.get('code')}] {li.get('message')}",
                        }
                    )

        pytest_summary = "not_present"
        pytest_output = ""
        if has_tests:
            env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONPATH": str(repo_dir)}
            pproc = subprocess.run(
                [sys.executable, "-m", "pytest", "-q", "--tb=short"],
                cwd=str(repo_dir),
                env=env,
                capture_output=True,
                text=True,
                check=False,
                timeout=30,
            )
            pytest_output = ((pproc.stdout or "") + "\n" + (pproc.stderr or "")).strip()[:3000]
            pytest_summary = "passed" if pproc.returncode == 0 else f"failed(rc={pproc.returncode})"
            if pproc.returncode != 0:
                failed_targets: list[str] = []
                for line in pytest_output.splitlines():
                    if line.startswith("FAILED "):
                        failed_targets.append(line.removeprefix("FAILED ").strip())
                # Also extract source file mentioned in traceback if any
                tb_file = None
                for line in pytest_output.splitlines():
                    m = re.match(r"^([A-Za-z0-9_./\\-]+\.py):(\d+):", line.strip())
                    if m and not m.group(1).replace("\\", "/").startswith(("tests/", "test_")):
                        tb_file = m.group(1).replace("\\", "/")
                findings.append(
                    {
                        "kind": "test_failure",
                        "file_path": tb_file or (failed_targets[0].split("::")[0] if failed_targets else "tests/"),
                        "line": 1,
                        "code": "PYTEST_FAIL",
                        "message": f"Pytest failure ({len(failed_targets) or 1} failed): {'; '.join(failed_targets[:4]) or pytest_output.splitlines()[-1]}",
                        "output": pytest_output,
                    }
                )

        node_scan = self._scan_node_workspace(repo_dir, findings) if repo_mode == "custom" else {"present": False, "node_test_status": "not_present"}

        return {
            "healthy": len(findings) == 0,
            "finding_count": len(findings),
            "findings": findings[:50],
            "scanned_configs": scanned_configs,
            "scanned_python_files": scanned_py,
            "scanned_ts_js_files": scanned_ts_js,
            "pytest_status": pytest_summary,
            "pytest_output": pytest_output,
            "node_scan": node_scan,
            "node_test_status": node_scan.get("node_test_status", "not_present"),
        }

    def scan_repository_issues(self, run_id: str) -> dict[str, Any]:
        dep = self.deployed_dir(run_id)
        if not self.repo_exists(run_id):
            raise FileNotFoundError(f"Sandbox repository missing for run '{run_id}'.")
        return self._scan_directory(dep, repo_mode=self._repo_mode(run_id))

    def head_revision(self, run_id: str) -> str:
        dep = self.deployed_dir(run_id)
        if not self.repo_exists(run_id):
            raise FileNotFoundError(f"Sandbox repository missing for run '{run_id}'.")
        return _run_git(dep, ["rev-parse", "HEAD"]).stdout.strip()

    def _resolve_safe_file(self, repo_dir: Path, rel_path: str) -> Path:
        norm = normalize_repo_relative_path(rel_path)
        if norm is None:
            raise ValueError(f"Unsafe repository path '{rel_path}' rejected.")
        resolved_root = repo_dir.resolve()
        candidate = (resolved_root / norm).resolve()
        try:
            candidate.relative_to(resolved_root)
        except ValueError as exc:
            raise ValueError(f"Path '{rel_path}' escapes sandbox repository root.") from exc
        if ".git" in candidate.parts:
            raise ValueError("Direct inspection of .git internals is forbidden.")
        return candidate

    def list_repo_files(self, run_id: str, subdir: str | None = None) -> list[str]:
        dep = self.deployed_dir(run_id)
        if not self.repo_exists(run_id):
            return []
        base = self._resolve_safe_file(dep, subdir) if subdir else dep.resolve()
        if not base.exists() or not base.is_dir():
            return []
        root = dep.resolve()
        files: list[str] = []
        for p in sorted(base.rglob("*")):
            if p.is_file() and not any(part in IGNORED_SCAN_PARTS for part in p.relative_to(root).parts):
                files.append(p.relative_to(root).as_posix())
        return files[:300]

    def read_repo_file(
        self, run_id: str, rel_path: str, *, start_line: int = 1, end_line: int = 150
    ) -> dict[str, Any]:
        dep = self.deployed_dir(run_id)
        target = self._resolve_safe_file(dep, rel_path)
        if not target.exists() or not target.is_file():
            raise FileNotFoundError(f"File '{rel_path}' not found in repository.")
        lines = target.read_text(encoding="utf-8").splitlines()
        s_idx = max(1, start_line)
        e_idx = min(len(lines), max(s_idx, end_line), s_idx + 199)
        excerpt = "\n".join(f"{idx}: {lines[idx - 1]}" for idx in range(s_idx, e_idx + 1))
        return {
            "file_path": normalize_repo_relative_path(rel_path),
            "revision": self.head_revision(run_id),
            "start_line": s_idx,
            "end_line": e_idx,
            "total_lines": len(lines),
            "content": excerpt,
        }

    def search_repository(self, run_id: str, query: str, *, max_hits: int = 20) -> list[dict[str, Any]]:
        terms = [t.lower() for t in re.findall(r"[a-zA-Z0-9_.-]+", query) if t]
        if not terms:
            return []
        dep = self.deployed_dir(run_id)
        hits: list[dict[str, Any]] = []
        for rel in self.list_repo_files(run_id):
            fpath = dep / rel
            try:
                lines = fpath.read_text(encoding="utf-8").splitlines()
            except UnicodeDecodeError:
                continue
            for idx, line in enumerate(lines, start=1):
                low = line.lower()
                if any(t in low for t in terms):
                    hits.append({"file_path": rel, "line": idx, "snippet": line.strip()[:160]})
                    if len(hits) >= max(1, min(max_hits, 40)):
                        return hits
        return hits

    def get_commit_diff(self, run_id: str, sha: str) -> dict[str, Any]:
        dep = self.deployed_dir(run_id)
        clean_sha = sha.strip()
        if not SHA_RE.match(clean_sha):
            raise ValueError(f"Invalid commit SHA format '{sha}'.")
        proc = _run_git(dep, ["show", "--no-color", "--stat", "--patch", clean_sha])
        if proc.returncode != 0:
            raise ValueError(f"Unknown commit '{sha}' in repository.")
        return {"sha": clean_sha, "diff": proc.stdout[:8192]}

    def get_file_revision(self, run_id: str, rel_path: str) -> dict[str, Any]:
        dep = self.deployed_dir(run_id)
        norm = normalize_repo_relative_path(rel_path)
        if not norm:
            raise ValueError(f"Unsafe path '{rel_path}'.")
        self._resolve_safe_file(dep, norm)
        head = self.head_revision(run_id)
        proc = _run_git(dep, ["log", "-n", "10", "--format=%H|%h|%an|%ai|%s", "--", norm])
        commits = []
        for line in proc.stdout.strip().splitlines():
            parts = line.split("|", 4)
            if len(parts) == 5:
                commits.append(
                    {"sha": parts[0], "short_sha": parts[1], "author": parts[2], "at": parts[3], "message": parts[4]}
                )
        return {"file_path": norm, "head_revision": head, "short_head_revision": head[:7], "commits": commits}

    def _revision_matches(self, head_sha: str, expected_rev: str) -> bool:
        exp = expected_rev.strip()
        if not exp or not SHA_RE.match(exp):
            return False
        return head_sha == exp or head_sha.startswith(exp)

    def _run_behavioral_workload(
        self,
        repo_dir: Path,
        *,
        persistent_upstream_fault: bool = False,
        metastable_retry_storm: bool = False,
    ) -> dict[str, Any]:
        script = repo_dir / "services" / "mesh_runtime.py"
        code = (
            "import json; from pathlib import Path; "
            f"from services.mesh_runtime import evaluate_mesh_workload; "
            f"print(json.dumps(evaluate_mesh_workload(Path({str(repo_dir)!r}), "
            f"persistent_upstream_fault={bool(persistent_upstream_fault)!r}, "
            f"metastable_retry_storm={bool(metastable_retry_storm)!r})))"
        )
        proc = subprocess.run(
            [sys.executable, "-c", code],
            cwd=str(repo_dir),
            capture_output=True,
            text=True,
            check=False,
            timeout=15,
        )
        if proc.returncode != 0 or not script.exists():
            return {"healthy": False, "error_rate": 0.142, "burn_rate": 142.0, "error": proc.stderr.strip()}
        return dict(json.loads(proc.stdout.strip()))

    def evaluate_deployed_workload(
        self,
        run_id: str,
        *,
        persistent_upstream_fault: bool = False,
        metastable_retry_storm: bool = False,
    ) -> dict[str, Any]:
        dep = self.deployed_dir(run_id)
        if not self.repo_exists(run_id):
            raise FileNotFoundError(f"No sandbox repo for run '{run_id}'.")
        return self._run_behavioral_workload(
            dep,
            persistent_upstream_fault=persistent_upstream_fault,
            metastable_retry_storm=metastable_retry_storm,
        )

    def validate_candidate_patch(
        self,
        run_id: str,
        patch: CodePatchProposal,
        *,
        persistent_upstream_fault: bool = False,
        metastable_retry_storm: bool = False,
    ) -> dict[str, Any]:
        """Run 3-stage validation inside an isolated candidate Git clone without touching deployed."""
        repo_mode = self._repo_mode(run_id)
        scope = validate_patch_scope(patch.file_path, repo_mode=repo_mode)
        if not scope.allowed:
            return {
                "passed": False,
                "patch_kind": scope.patch_kind,
                "requires_human_approval": scope.requires_human_approval,
                "reason": scope.reason,
                "stages": {
                    "structural": {"passed": False, "reason": scope.reason},
                    "invariant_tests": {"passed": False, "reason": "Skipped due to blocked patch scope."},
                    "behavioral_replay": {"passed": False, "reason": "Skipped due to blocked patch scope."},
                },
            }

        if scope.patch_kind == "source" and repo_mode != "custom":
            return {
                "passed": False,
                "patch_kind": "source",
                "requires_human_approval": True,
                "reason": "Source-code modification requires isolated human review before autonomous deployment.",
                "stages": {
                    "structural": {"passed": False, "reason": "Source patch gated for human review."},
                    "invariant_tests": {"passed": False, "reason": "Skipped."},
                    "behavioral_replay": {"passed": False, "reason": "Skipped."},
                },
            }

        dep = self.deployed_dir(run_id)
        head_sha = self.head_revision(run_id)
        if not self._revision_matches(head_sha, patch.expected_revision):
            msg = f"Stale Git revision: expected '{patch.expected_revision}', deployed HEAD is '{head_sha[:7]}'."
            return {
                "passed": False,
                "patch_kind": scope.patch_kind,
                "requires_human_approval": True,
                "reason": msg,
                "deployed_revision": head_sha,
                "stages": {
                    "structural": {"passed": False, "reason": msg},
                    "invariant_tests": {"passed": False, "reason": "Aborted on stale revision."},
                    "behavioral_replay": {"passed": False, "reason": "Aborted on stale revision."},
                },
            }

        norm_path = normalize_repo_relative_path(patch.file_path) or patch.file_path
        cand_dir = self.run_dir(run_id) / "candidates" / f"cand-{uuid.uuid4().hex[:8]}"
        cand_dir.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(dep, cand_dir, ignore=shutil.ignore_patterns("node_modules", ".next"))
        node_links = self._link_candidate_node_modules(dep, cand_dir)

        try:
            target_file = self._resolve_safe_file(cand_dir, norm_path)
            if not target_file.exists():
                return {
                    "passed": False,
                    "patch_kind": scope.patch_kind,
                    "requires_human_approval": True,
                    "reason": f"Target file '{norm_path}' does not exist in candidate workspace.",
                    "stages": {"structural": {"passed": False, "reason": "File not found."}},
                }

            if scope.patch_kind == "source":
                orig_text = target_file.read_text(encoding="utf-8")
                try:
                    updated_text = apply_bounded_source_snippet(
                        orig_text,
                        patch.expected_current_value,
                        patch.proposed_value,
                        file_path=norm_path,
                    )
                except ValueError as exc:
                    msg = str(exc)
                    return {
                        "passed": False,
                        "patch_kind": "source",
                        "requires_human_approval": True,
                        "reason": msg,
                        "deployed_revision": head_sha,
                        "stages": {
                            "structural": {"passed": False, "reason": msg},
                            "invariant_tests": {"passed": False, "reason": "Skipped after source syntax/snippet error."},
                            "behavioral_replay": {"passed": False, "reason": "Skipped."},
                        },
                    }
                target_file.write_text(updated_text, encoding="utf-8")
                diff_proc = _run_git(cand_dir, ["diff", "--no-color"])
                unified_diff = diff_proc.stdout.strip()

                dep_scan = self._scan_directory(dep, repo_mode="custom")
                cand_scan = self._scan_directory(cand_dir, repo_mode="custom")
                dep_file_errs = sum(1 for f in dep_scan["findings"] if f.get("file_path") == norm_path)
                cand_file_errs = sum(
                    1
                    for f in cand_scan["findings"]
                    if f.get("file_path") == norm_path and f.get("kind") in {"lint_error", "config_error"}
                )
                file_lint_clear = cand_file_errs == 0
                node_tests_ok = cand_scan.get("node_test_status", "not_present") in {"not_present"} or (
                    "failed" not in str(cand_scan.get("node_test_status", ""))
                    or (
                        cand_scan.get("node_test_status") == dep_scan.get("node_test_status")
                        and file_lint_clear
                    )
                )
                inv_passed = cand_scan["pytest_status"] in {"passed", "not_present"} and node_tests_ok and file_lint_clear
                beh_passed = (
                    cand_scan["finding_count"] < dep_scan["finding_count"]
                    or cand_file_errs < dep_file_errs
                    or cand_scan["healthy"]
                )
                all_passed = bool(inv_passed and beh_passed)
                return {
                    "passed": all_passed,
                    "patch_kind": "source",
                    "requires_human_approval": True,
                    "file_path": norm_path,
                    "resolved_field_path": patch.field_path or "source_snippet",
                    "previous_value": patch.expected_current_value,
                    "proposed_value": patch.proposed_value,
                    "deployed_revision": head_sha,
                    "unified_diff": unified_diff,
                    "reason": (
                        "Candidate source patch passed syntax, lint/typecheck, and test checks (human approval required)."
                        if all_passed
                        else f"Candidate source validation failed: pytest={cand_scan['pytest_status']}, node_test={cand_scan.get('node_test_status')}, findings={cand_scan['finding_count']}."
                    ),
                    "stages": {
                        "structural": {"passed": True, "reason": f"Unique snippet applied on {norm_path}."},
                        "invariant_tests": {
                            "passed": inv_passed,
                            "reason": f"pytest={cand_scan['pytest_status']}; node_test={cand_scan.get('node_test_status')}; file_lint_clear={file_lint_clear}",
                        },
                        "behavioral_replay": {
                            "passed": beh_passed,
                            "reason": f"Findings {dep_scan['finding_count']} -> {cand_scan['finding_count']} (file errors {dep_file_errs} -> {cand_file_errs}, healthy={cand_scan['healthy']}).",
                            "deployed_findings": dep_scan["finding_count"],
                            "candidate_findings": cand_scan["finding_count"],
                        },
                    },
                }

            raw_text = target_file.read_text(encoding="utf-8")
            raw_doc = json.loads(raw_text) if norm_path.lower().endswith(".json") else yaml.safe_load(raw_text)
            updates = [
                {
                    "field_path": patch.field_path,
                    "expected_current_value": patch.expected_current_value,
                    "proposed_value": patch.proposed_value,
                },
                *list(patch.additional_updates or []),
            ]
            patched_doc = raw_doc
            resolved_fields: list[str] = []
            old_vals: list[str] = []
            new_vals: list[str] = []
            for upd in updates:
                rfield = _resolve_field_path(patched_doc, str(upd["field_path"]))
                actual_val = str(read_structured_field(patched_doc, rfield))
                exp_val = str(upd.get("expected_current_value", "")).strip()
                if actual_val != exp_val:
                    msg = (
                        f"Expected current value mismatch on {norm_path}:{rfield} "
                        f"(expected '{exp_val}', actual '{actual_val}')."
                    )
                    return {
                        "passed": False,
                        "patch_kind": scope.patch_kind,
                        "requires_human_approval": True,
                        "reason": msg,
                        "deployed_revision": head_sha,
                        "stages": {"structural": {"passed": False, "reason": msg}},
                    }
                patched_doc, old_v, new_v = set_structured_field(patched_doc, rfield, str(upd["proposed_value"]))
                resolved_fields.append(rfield)
                old_vals.append(str(old_v))
                new_vals.append(str(new_v))
            resolved_field = ", ".join(resolved_fields)
            old_val = ", ".join(old_vals)
            new_val = ", ".join(new_vals)
            sem = validate_manifest_semantics(patched_doc, norm_path, repo_mode=repo_mode)
            if not sem.passed:
                return {
                    "passed": False,
                    "patch_kind": scope.patch_kind,
                    "requires_human_approval": True,
                    "reason": sem.reason,
                    "deployed_revision": head_sha,
                    "stages": {
                        "structural": {"passed": False, "reason": sem.reason},
                        "invariant_tests": {"passed": False, "reason": "Skipped after structural failure."},
                        "behavioral_replay": {"passed": False, "reason": "Skipped after structural failure."},
                    },
                }

            serialized = (
                json.dumps(patched_doc, indent=2) + "\n"
                if norm_path.lower().endswith(".json")
                else yaml.safe_dump(patched_doc, sort_keys=False)
            )
            target_file.write_text(serialized, encoding="utf-8")
            diff_proc = _run_git(cand_dir, ["diff", "--no-color"])
            unified_diff = diff_proc.stdout.strip()

            if repo_mode == "custom":
                dep_scan = self._scan_directory(dep, repo_mode="custom")
                cand_scan = self._scan_directory(cand_dir, repo_mode="custom")
                inv_passed = cand_scan["pytest_status"] in {"passed", "not_present"}
                beh_passed = cand_scan["finding_count"] < dep_scan["finding_count"] or cand_scan["healthy"]
                all_passed = bool(sem.passed and inv_passed and beh_passed)
                return {
                    "passed": all_passed,
                    "patch_kind": scope.patch_kind,
                    "requires_human_approval": scope.requires_human_approval,
                    "file_path": norm_path,
                    "resolved_field_path": resolved_field,
                    "previous_value": str(old_val),
                    "proposed_value": str(new_val),
                    "deployed_revision": head_sha,
                    "unified_diff": unified_diff,
                    "reason": (
                        "All 3 custom-repo validation stages passed (structural + repo tests/lint + issue reduction)."
                        if all_passed
                        else f"Custom-repo validation failed: pytest={cand_scan['pytest_status']}, findings={cand_scan['finding_count']}."
                    ),
                    "stages": {
                        "structural": {"passed": sem.passed, "reason": sem.reason},
                        "invariant_tests": {"passed": inv_passed, "reason": f"pytest={cand_scan['pytest_status']}"},
                        "behavioral_replay": {
                            "passed": beh_passed,
                            "reason": f"Scan findings {dep_scan['finding_count']} -> {cand_scan['finding_count']} (healthy={cand_scan['healthy']}).",
                            "deployed_findings": dep_scan["finding_count"],
                            "candidate_findings": cand_scan["finding_count"],
                        },
                    },
                }

            # Stage 2: Trusted invariant tests (fresh copy from canonical target_repo so tests cannot be tampered)
            trusted_tests = self.target_repo_dir / "tests" / "test_mesh_invariants.py"
            cand_test = cand_dir / "tests" / "test_mesh_invariants.py"
            cand_test.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(trusted_tests, cand_test)
            test_proc = subprocess.run(
                [sys.executable, "-m", "pytest", "tests/test_mesh_invariants.py", "-q"],
                cwd=str(cand_dir),
                capture_output=True,
                text=True,
                check=False,
                timeout=20,
            )
            inv_passed = test_proc.returncode == 0
            inv_reason = (test_proc.stdout or test_proc.stderr).strip()[:400]

            # Stage 3: Behavioral workload replay (deployed faulty vs candidate patched)
            faulty_eval = self._run_behavioral_workload(dep)
            cand_eval = self._run_behavioral_workload(
                cand_dir,
                persistent_upstream_fault=persistent_upstream_fault,
                metastable_retry_storm=metastable_retry_storm,
            )
            beh_passed = bool(cand_eval.get("healthy")) or (
                float(cand_eval.get("error_rate", 1.0)) < float(faulty_eval.get("error_rate", 0.0))
                and float(cand_eval.get("error_rate", 1.0)) <= 0.001
            )
            beh_reason = (
                f"Deployed err={faulty_eval.get('error_rate')} -> Candidate err={cand_eval.get('error_rate')} "
                f"(healthy={cand_eval.get('healthy')})."
            )

            all_passed = bool(sem.passed and inv_passed and beh_passed)
            return {
                "passed": all_passed,
                "patch_kind": scope.patch_kind,
                "requires_human_approval": scope.requires_human_approval,
                "file_path": norm_path,
                "resolved_field_path": resolved_field,
                "previous_value": str(old_val),
                "proposed_value": str(new_val),
                "deployed_revision": head_sha,
                "unified_diff": unified_diff,
                "reason": (
                    "All 3 validation stages passed (structural + invariant tests + behavioral replay)."
                    if all_passed
                    else f"Validation failed: invariant={inv_passed}, behavioral={beh_passed} ({beh_reason})"
                ),
                "stages": {
                    "structural": {"passed": sem.passed, "reason": sem.reason},
                    "invariant_tests": {"passed": inv_passed, "reason": inv_reason},
                    "behavioral_replay": {
                        "passed": beh_passed,
                        "reason": beh_reason,
                        "faulty_error_rate": faulty_eval.get("error_rate"),
                        "candidate_error_rate": cand_eval.get("error_rate"),
                    },
                },
            }
        finally:
            self._unlink_candidate_links(node_links)
            shutil.rmtree(cand_dir, ignore_errors=True)

    def deploy_validated_patch(
        self,
        run_id: str,
        patch: CodePatchProposal,
        *,
        actor: str,
    ) -> dict[str, Any]:
        """Apply a validated config or approved source patch onto a remediation branch and merge locally."""
        repo_mode = self._repo_mode(run_id)
        scope = validate_patch_scope(patch.file_path, repo_mode=repo_mode)
        if not scope.allowed:
            raise ValueError(scope.reason)

        dep = self.deployed_dir(run_id)
        head_before = self.head_revision(run_id)
        if not self._revision_matches(head_before, patch.expected_revision):
            raise ValueError(
                f"Stale revision before deployment: expected '{patch.expected_revision}', actual '{head_before[:7]}'."
            )
        norm_path = normalize_repo_relative_path(patch.file_path) or patch.file_path
        target_file = self._resolve_safe_file(dep, norm_path)

        if scope.patch_kind == "source":
            orig_text = target_file.read_text(encoding="utf-8")
            updated_text = apply_bounded_source_snippet(
                orig_text,
                patch.expected_current_value,
                patch.proposed_value,
                file_path=norm_path,
            )
            branch = f"fix/{re.sub(r'[^a-zA-Z0-9_-]', '-', run_id.lower())}-{uuid.uuid4().hex[:4]}"
            _run_git(dep, ["checkout", "-b", branch])
            target_file.write_text(updated_text, encoding="utf-8")
            _run_git(dep, ["config", "user.name", actor])
            _run_git(dep, ["add", norm_path])
            _run_git(dep, ["commit", "-m", f"Fix source {norm_path}: {patch.rationale[:60]}"])
            _run_git(dep, ["checkout", "main"])
            _run_git(dep, ["merge", "--no-ff", branch, "-m", f"Merge {branch} ({patch.rationale[:80]})"])
            head_after = self.head_revision(run_id)
            diff_proc = _run_git(dep, ["diff", "--no-color", head_before, head_after])
            return {
                "remediation_mode": "local_git_merge",
                "branch": branch,
                "previous_sha": head_before,
                "deployed_sha": head_after,
                "file_path": norm_path,
                "field_path": patch.field_path or "source_snippet",
                "previous_value": patch.expected_current_value,
                "deployed_value": patch.proposed_value,
                "unified_diff": diff_proc.stdout.strip(),
            }

        raw_text = target_file.read_text(encoding="utf-8")
        raw_doc = json.loads(raw_text) if norm_path.lower().endswith(".json") else yaml.safe_load(raw_text)
        updates = [
            {
                "field_path": patch.field_path,
                "expected_current_value": patch.expected_current_value,
                "proposed_value": patch.proposed_value,
            },
            *list(patch.additional_updates or []),
        ]
        patched_doc = raw_doc
        resolved_fields: list[str] = []
        old_vals: list[str] = []
        new_vals: list[str] = []
        for upd in updates:
            rfield = _resolve_field_path(patched_doc, str(upd["field_path"]))
            actual_val = str(read_structured_field(patched_doc, rfield))
            exp_val = str(upd.get("expected_current_value", "")).strip()
            if actual_val != exp_val:
                raise ValueError(
                    f"Target value drifted before deployment on {norm_path}:{rfield}: expected '{exp_val}', actual '{actual_val}'."
                )
            patched_doc, old_v, new_v = set_structured_field(patched_doc, rfield, str(upd["proposed_value"]))
            resolved_fields.append(rfield)
            old_vals.append(str(old_v))
            new_vals.append(str(new_v))
        resolved_field = ", ".join(resolved_fields)
        old_val = ", ".join(old_vals)
        new_val = ", ".join(new_vals)

        branch = f"fix/{re.sub(r'[^a-zA-Z0-9_-]', '-', run_id.lower())}-{uuid.uuid4().hex[:4]}"
        _run_git(dep, ["checkout", "-b", branch])
        serialized = (
            json.dumps(patched_doc, indent=2) + "\n"
            if norm_path.lower().endswith(".json")
            else yaml.safe_dump(patched_doc, sort_keys=False)
        )
        target_file.write_text(serialized, encoding="utf-8")

        _run_git(dep, ["config", "user.name", actor])
        _run_git(dep, ["add", norm_path])
        _run_git(dep, ["commit", "-m", f"Fix {norm_path} {resolved_field}: {old_val} -> {new_val}"])
        _run_git(dep, ["checkout", "main"])
        _run_git(dep, ["merge", "--no-ff", branch, "-m", f"Merge {branch} ({patch.rationale[:80]})"])
        head_after = self.head_revision(run_id)
        diff_proc = _run_git(dep, ["diff", "--no-color", head_before, head_after])

        return {
            "remediation_mode": "local_git_merge",
            "branch": branch,
            "previous_sha": head_before,
            "deployed_sha": head_after,
            "file_path": norm_path,
            "field_path": resolved_field,
            "previous_value": str(old_val),
            "deployed_value": str(new_val),
            "unified_diff": diff_proc.stdout.strip(),
        }

    def rollback_to_revision(self, run_id: str, sha: str, *, actor: str) -> dict[str, Any]:
        """Revert deployed repo back to baseline/previous revision if post-action check fails."""
        dep = self.deployed_dir(run_id)
        head_before = self.head_revision(run_id)
        _run_git(dep, ["config", "user.name", actor])
        _run_git(dep, ["revert", "--no-edit", "HEAD"])
        head_after = self.head_revision(run_id)
        return {
            "remediation_mode": "local_git_revert",
            "reverted_from": head_before,
            "deployed_sha": head_after,
        }
