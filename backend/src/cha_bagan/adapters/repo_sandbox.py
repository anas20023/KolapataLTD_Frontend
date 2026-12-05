from __future__ import annotations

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
    normalize_repo_relative_path,
    read_structured_field,
    set_structured_field,
    validate_manifest_semantics,
    validate_patch_scope,
)

DEFAULT_TARGET_REPO_DIR = Path(__file__).resolve().parents[3] / "target_repo"
DEFAULT_SANDBOX_BASE_DIR = Path(__file__).resolve().parents[3] / ".sim_repos"
SHA_RE = re.compile(r"^[0-9a-fA-F]{7,40}$")


def _sandbox_root() -> Path:
    custom = os.getenv("CHA_BAGAN_SANDBOX_DIR", "").strip()
    return Path(custom) if custom else DEFAULT_SANDBOX_BASE_DIR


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
        return {
            "run_id": run_id,
            "deployed_dir": str(dep),
            "baseline_sha": base_sha,
            "head_sha": head_sha,
            "short_head_sha": head_sha[:7],
            "fault_commits": applied_commits,
        }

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
            if p.is_file() and ".git" not in p.parts and "__pycache__" not in p.parts:
                files.append(p.relative_to(root).as_posix())
        return files[:100]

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
        scope = validate_patch_scope(patch.file_path)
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

        if scope.patch_kind == "source":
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
        shutil.copytree(dep, cand_dir)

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

            raw_doc = yaml.safe_load(target_file.read_text(encoding="utf-8"))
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
            sem = validate_manifest_semantics(patched_doc, norm_path)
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

            target_file.write_text(yaml.safe_dump(patched_doc, sort_keys=False), encoding="utf-8")
            diff_proc = _run_git(cand_dir, ["diff", "--no-color"])
            unified_diff = diff_proc.stdout.strip()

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
            shutil.rmtree(cand_dir, ignore_errors=True)

    def deploy_validated_patch(
        self,
        run_id: str,
        patch: CodePatchProposal,
        *,
        actor: str,
    ) -> dict[str, Any]:
        """Apply a validated config patch onto a remediation branch and merge locally."""
        dep = self.deployed_dir(run_id)
        head_before = self.head_revision(run_id)
        if not self._revision_matches(head_before, patch.expected_revision):
            raise ValueError(
                f"Stale revision before deployment: expected '{patch.expected_revision}', actual '{head_before[:7]}'."
            )
        norm_path = normalize_repo_relative_path(patch.file_path) or patch.file_path
        target_file = self._resolve_safe_file(dep, norm_path)
        raw_doc = yaml.safe_load(target_file.read_text(encoding="utf-8"))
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
        target_file.write_text(yaml.safe_dump(patched_doc, sort_keys=False), encoding="utf-8")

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
