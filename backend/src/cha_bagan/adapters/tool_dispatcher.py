from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from cha_bagan.adapters.db import SqlAlchemyAuditStore
from cha_bagan.adapters.rag import HybridKnowledgeIndex
from cha_bagan.adapters.repo_sandbox import SandboxRepoManager
from cha_bagan.domain.code_patch import CodePatchProposal

KNOWN_SERVICES = frozenset(
    {
        "gateway-edge",
        "payments-api",
        "ledger-service",
        "kyc-service",
        "fx-rates-service",
        "fx-rates-cache",
        "settlement-service",
        "notification-service",
    }
)

TOPOLOGY_EDGES = [
    {"source": "gateway-edge", "target": "payments-api", "protocol": "HTTP/gRPC"},
    {"source": "payments-api", "target": "ledger-service", "protocol": "gRPC"},
    {"source": "payments-api", "target": "kyc-service", "protocol": "gRPC"},
    {"source": "payments-api", "target": "fx-rates-service", "protocol": "HTTP/2"},
    {"source": "payments-api", "target": "settlement-service", "protocol": "async"},
    {"source": "payments-api", "target": "notification-service", "protocol": "async"},
]

READ_TOOL_NAMES = frozenset(
    {
        "query_metrics",
        "query_logs",
        "get_trace",
        "get_failed_spans",
        "get_service_health",
        "get_dependencies",
        "list_changes",
        "get_revision",
        "get_controller_state",
        "get_slo_status",
        "search_knowledge",
        "list_repo_files",
        "read_repo_file",
        "search_repository",
        "get_commit_diff",
        "get_file_revision",
    }
)

PROPOSAL_TOOL_NAMES = frozenset({"propose_attribution", "propose_plan", "propose_code_patch", "ask_operator"})
ALL_TOOL_NAMES = READ_TOOL_NAMES | PROPOSAL_TOOL_NAMES

TOOL_DECLARATION_SPECS: list[dict[str, Any]] = [
    {
        "name": "query_metrics",
        "description": "Query bounded metric series observed up to the current simulated clock.",
        "parameters_json_schema": {
            "type": "object",
            "properties": {
                "service": {"type": "string", "description": "Exact service ID (optional)"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50},
            },
        },
    },
    {
        "name": "query_logs",
        "description": "Query log lines emitted up to the current simulated clock.",
        "parameters_json_schema": {
            "type": "object",
            "properties": {
                "service": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50},
            },
        },
    },
    {
        "name": "get_trace",
        "description": "Fetch spans belonging to a trace_id observed in the current run.",
        "parameters_json_schema": {
            "type": "object",
            "properties": {"trace_id": {"type": "string"}},
            "required": ["trace_id"],
        },
    },
    {
        "name": "get_failed_spans",
        "description": "Return error/failed trace spans observed up to the simulated clock.",
        "parameters_json_schema": {
            "type": "object",
            "properties": {"service": {"type": "string"}, "limit": {"type": "integer", "minimum": 1, "maximum": 50}},
        },
    },
    {
        "name": "get_service_health",
        "description": "Return readiness and pod/error summary for an exact known service ID.",
        "parameters_json_schema": {
            "type": "object",
            "properties": {"service": {"type": "string"}},
            "required": ["service"],
        },
    },
    {
        "name": "get_dependencies",
        "description": "Return service-mesh upstream/downstream edges from verified topology.",
        "parameters_json_schema": {"type": "object", "properties": {"service": {"type": "string"}}},
    },
    {
        "name": "list_changes",
        "description": "List config/git/gitops/k8s_audit/feature_flag change events up to simulated clock.",
        "parameters_json_schema": {
            "type": "object",
            "properties": {"source": {"type": "string"}, "object_name": {"type": "string"}, "limit": {"type": "integer", "minimum": 1, "maximum": 50}},
        },
    },
    {
        "name": "get_revision",
        "description": "Inspect one exact configuration revision by commit SHA or change ID.",
        "parameters_json_schema": {
            "type": "object",
            "properties": {"change_id": {"type": "string"}},
            "required": ["change_id"],
        },
    },
    {
        "name": "get_controller_state",
        "description": "Return GitOps/ArgoCD/Flux sync and self-heal state for the current run.",
        "parameters_json_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "get_slo_status",
        "description": "Return computed incident severity/SLO summary up to simulated clock (no expected answer).",
        "parameters_json_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "search_knowledge",
        "description": "Search curated SRE knowledge docs (Envoy flags, SLO math, topology, GitOps safety).",
        "parameters_json_schema": {
            "type": "object",
            "properties": {"query": {"type": "string"}, "top_k": {"type": "integer", "minimum": 1, "maximum": 8}},
            "required": ["query"],
        },
    },
    {
        "name": "list_repo_files",
        "description": "List files inside the isolated deployed Git repository for the current run.",
        "parameters_json_schema": {
            "type": "object",
            "properties": {"subdir": {"type": "string", "description": "Optional relative subdirectory"}},
        },
    },
    {
        "name": "read_repo_file",
        "description": "Read bounded lines of a YAML manifest or source file inside the deployed sandbox repo.",
        "parameters_json_schema": {
            "type": "object",
            "properties": {
                "file_path": {"type": "string"},
                "start_line": {"type": "integer", "minimum": 1},
                "end_line": {"type": "integer", "minimum": 1},
            },
            "required": ["file_path"],
        },
    },
    {
        "name": "search_repository",
        "description": "Search code and YAML manifests inside the deployed sandbox repository.",
        "parameters_json_schema": {
            "type": "object",
            "properties": {"query": {"type": "string"}, "max_hits": {"type": "integer", "minimum": 1, "maximum": 40}},
            "required": ["query"],
        },
    },
    {
        "name": "get_commit_diff",
        "description": "Inspect the git diff for a specific commit SHA in the deployed sandbox repository.",
        "parameters_json_schema": {
            "type": "object",
            "properties": {"sha": {"type": "string"}},
            "required": ["sha"],
        },
    },
    {
        "name": "get_file_revision",
        "description": "Inspect Git commit history and current HEAD SHA for a specific repository file.",
        "parameters_json_schema": {
            "type": "object",
            "properties": {"file_path": {"type": "string"}},
            "required": ["file_path"],
        },
    },
    {
        "name": "propose_code_patch",
        "description": "Propose a structured field-level fix against a verified repository file and Git revision; validated in an isolated candidate clone before review/execution.",
        "parameters_json_schema": {
            "type": "object",
            "properties": {
                "file_path": {"type": "string"},
                "field_path": {"type": "string"},
                "expected_current_value": {"type": "string"},
                "proposed_value": {"type": "string"},
                "expected_revision": {"type": "string"},
                "evidence_ids": {"type": "array", "items": {"type": "string"}},
                "rationale": {"type": "string"},
                "symptom_service": {"type": "string"},
                "mechanism": {"type": "string"},
                "object_kind": {"type": "string"},
                "object_name": {"type": "string"},
                "additional_updates": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "field_path": {"type": "string"},
                            "expected_current_value": {"type": "string"},
                            "proposed_value": {"type": "string"},
                        },
                        "required": ["field_path", "expected_current_value", "proposed_value"],
                    },
                },
            },
            "required": [
                "file_path",
                "field_path",
                "expected_current_value",
                "proposed_value",
                "expected_revision",
                "evidence_ids",
                "rationale",
            ],
        },
    },
    {
        "name": "propose_attribution",
        "description": "Submit evidence-backed root cause attribution proposal or needs_review abstention.",
        "parameters_json_schema": {
            "type": "object",
            "properties": {
                "disposition": {"type": "string", "enum": ["propose", "needs_review"]},
                "symptom_service": {"type": "string"},
                "object_kind": {"type": "string"},
                "object_name": {"type": "string"},
                "field": {"type": "string"},
                "previous_value": {"type": "string"},
                "current_value": {"type": "string"},
                "change_id": {"type": "string"},
                "mechanism": {"type": "string"},
                "support_ids": {"type": "array", "items": {"type": "string"}},
                "contradict_ids": {"type": "array", "items": {"type": "string"}},
                "missing_evidence": {"type": "array", "items": {"type": "string"}},
                "summary": {"type": "string"},
            },
            "required": ["disposition", "symptom_service", "mechanism", "support_ids", "summary"],
        },
    },
    {
        "name": "propose_plan",
        "description": "Propose ordered remediation action from the recovery ladder.",
        "parameters_json_schema": {
            "type": "object",
            "properties": {
                "ladder_level": {"type": "string"},
                "action": {"type": "string"},
                "target": {"type": "string"},
                "evidence_ids": {"type": "array", "items": {"type": "string"}},
                "rationale": {"type": "string"},
            },
            "required": ["ladder_level", "action", "target", "evidence_ids", "rationale"],
        },
    },
    {
        "name": "ask_operator",
        "description": "Abstain when evidence is missing and request specific human input.",
        "parameters_json_schema": {
            "type": "object",
            "properties": {
                "question": {"type": "string"},
                "missing_evidence": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["question"],
        },
    },
]


class ToolDispatcher:
    """Server-bound typed dispatcher preventing scope escape, unknown coercion, and output leakage."""

    def __init__(
        self,
        *,
        store: SqlAlchemyAuditStore,
        incident_id: str,
        run_id: str | None = None,
        sim_clock_utc: datetime | None = None,
        phase: str = "pre_action",
        rag_index: HybridKnowledgeIndex | None = None,
        repo_manager: SandboxRepoManager | None = None,
        max_output_bytes: int = 16384,
    ) -> None:
        self.store = store
        self.incident_id = incident_id
        self.run_id = run_id
        self.sim_clock_utc = sim_clock_utc
        self.phase = phase
        self.rag_index = rag_index or HybridKnowledgeIndex()
        self.repo_manager = repo_manager or SandboxRepoManager()
        self.max_output_bytes = max_output_bytes
        self.seen_evidence_ids: set[str] = set()
        self.seen_rag_chunks: set[str] = set()

    def dispatch(self, tool_name: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
        if tool_name not in ALL_TOOL_NAMES:
            return {"ok": False, "error": f"Tool '{tool_name}' is rejected (not in server allowlist)."}
        clean_args = dict(args or {})
        svc = clean_args.get("service") or None
        if svc is not None and svc not in KNOWN_SERVICES:
            return {"ok": False, "error": f"Unknown service '{svc}'; exact service ID required."}

        if tool_name == "query_metrics":
            res = self._query_observations("metric", svc, int(clean_args.get("limit", 20)))
        elif tool_name == "query_logs":
            res = self._query_observations("log", svc, int(clean_args.get("limit", 20)))
        elif tool_name == "get_trace":
            tid = str(clean_args.get("trace_id", "")).strip()
            spans = self._query_observations("span", None, 50)
            matched = [s for s in spans if s["payload"].get("trace_id") == tid]
            res = matched if matched else {"ok": False, "error": f"Unknown trace_id '{tid}'."}
        elif tool_name == "get_failed_spans":
            spans = self._query_observations("span", svc, int(clean_args.get("limit", 25)))
            res = [
                s
                for s in spans
                if str(s["payload"].get("status_code", "200")).upper() == "ERROR"
                or (str(s["payload"].get("status_code", "200")).isdigit() and int(s["payload"]["status_code"]) >= 500)
                or s["payload"].get("attributes", {}).get("response_flags")
            ] or spans
        elif tool_name == "get_service_health":
            obs = self._query_observations(None, str(svc), 30)
            res = {"service": svc, "observation_count": len(obs), "observations": obs[:10]}
        elif tool_name == "get_dependencies":
            edges = (
                [e for e in TOPOLOGY_EDGES if e["source"] == svc or e["target"] == svc]
                if svc
                else TOPOLOGY_EDGES
            )
            res = {"edges": edges}
        elif tool_name == "list_changes":
            src = clean_args.get("source")
            obj = clean_args.get("object_name")
            lim = max(1, min(int(clean_args.get("limit", 20)), 50))
            revs = self.store.list_revisions(
                object_name=obj,
                limit=lim,
                source=src,
                run_id=self.run_id,
                max_ts=self.sim_clock_utc,
            )
            out = []
            for r in revs:
                eid = r.id.split(":", 1)[-1]
                self.seen_evidence_ids.add(eid)
                self.seen_evidence_ids.add(r.commit_sha)
                out.append(
                    {
                        "evidence_id": eid,
                        "change_id": r.commit_sha,
                        "object_kind": r.object_kind,
                        "object_name": r.object_name,
                        "field": r.field_name,
                        "previous_value": r.previous_value,
                        "current_value": r.current_value,
                        "author": r.author,
                        "committed_at": r.committed_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
                        "message": r.message,
                        "is_emergency": r.is_emergency,
                        "untrusted_data": True,
                    }
                )
            res = out
        elif tool_name == "get_revision":
            cid = str(clean_args.get("change_id", "")).strip()
            revs = self.store.list_revisions(run_id=self.run_id, max_ts=self.sim_clock_utc, limit=50)
            match = next((r for r in revs if r.commit_sha == cid or r.id.endswith(f":{cid}") or r.id == cid), None)
            if match is None:
                return {"ok": False, "error": f"Unknown change_id '{cid}' in active run."}
            eid = match.id.split(":", 1)[-1]
            self.seen_evidence_ids.add(eid)
            self.seen_evidence_ids.add(match.commit_sha)
            res = {
                "evidence_id": eid,
                "change_id": match.commit_sha,
                "object_kind": match.object_kind,
                "object_name": match.object_name,
                "field": match.field_name,
                "previous_value": match.previous_value,
                "current_value": match.current_value,
                "author": match.author,
                "committed_at": match.committed_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "message": match.message,
                "is_emergency": match.is_emergency,
            }
        elif tool_name == "get_controller_state":
            sim = self.store.get_simulation_run(self.run_id) if self.run_id else None
            raw_cs = (sim or {}).get("controller_state") or {}
            res = {
                "controllers": raw_cs.get("controllers", []),
                "self_heal_active": bool(raw_cs.get("self_heal_active", False)),
                "in_sync_window": bool(raw_cs.get("in_sync_window", False)),
            }
        elif tool_name == "get_slo_status":
            inc = self.store.get_incident(self.incident_id)
            if inc is None:
                return {"ok": False, "error": "Incident not found."}
            # Never project scenario_id, expected attributed_cause, or ruled_out!
            res = {
                "incident_id": inc.id,
                "summary": inc.summary,
                "severity": inc.severity.value,
                "severity_reason": inc.severity_reason,
                "status": inc.status.value,
                "error_budget_consumed": inc.error_budget_consumed,
            }
        elif tool_name == "search_knowledge":
            chunks = self.rag_index.search_knowledge(str(clean_args.get("query", "")), top_k=int(clean_args.get("top_k", 4)))
            for ch in chunks:
                self.seen_rag_chunks.add(ch["chunk_id"])
            res = {"chunks": chunks}
        elif tool_name in {"list_repo_files", "read_repo_file", "search_repository", "get_commit_diff", "get_file_revision"}:
            if not self.run_id or not self.repo_manager.repo_exists(self.run_id):
                return {"ok": False, "error": "No isolated Git repository attached to this incident run."}
            try:
                if tool_name == "list_repo_files":
                    files = self.repo_manager.list_repo_files(self.run_id, subdir=clean_args.get("subdir") or None)
                    for fp in files:
                        self.seen_evidence_ids.add(f"REPO:{fp}")
                    res = {"files": files, "head_revision": self.repo_manager.head_revision(self.run_id)}
                elif tool_name == "read_repo_file":
                    fp = str(clean_args.get("file_path", ""))
                    res = self.repo_manager.read_repo_file(
                        self.run_id,
                        fp,
                        start_line=int(clean_args.get("start_line", 1)),
                        end_line=int(clean_args.get("end_line", 150)),
                    )
                    self.seen_evidence_ids.add(f"REPO:{res['file_path']}")
                    self.seen_evidence_ids.add(res["revision"])
                elif tool_name == "search_repository":
                    hits = self.repo_manager.search_repository(
                        self.run_id,
                        str(clean_args.get("query", "")),
                        max_hits=int(clean_args.get("max_hits", 20)),
                    )
                    for h in hits:
                        self.seen_evidence_ids.add(f"REPO:{h['file_path']}")
                    res = {"hits": hits}
                elif tool_name == "get_commit_diff":
                    sha = str(clean_args.get("sha", ""))
                    res = self.repo_manager.get_commit_diff(self.run_id, sha)
                    self.seen_evidence_ids.add(res["sha"])
                else:
                    fp = str(clean_args.get("file_path", ""))
                    res = self.repo_manager.get_file_revision(self.run_id, fp)
                    self.seen_evidence_ids.add(f"REPO:{res['file_path']}")
                    self.seen_evidence_ids.add(res["head_revision"])
                    for c in res.get("commits", []):
                        self.seen_evidence_ids.add(c["sha"])
                        self.seen_evidence_ids.add(c["short_sha"])
            except (ValueError, FileNotFoundError) as exc:
                return {"ok": False, "error": str(exc)}
        elif tool_name == "propose_code_patch":
            sup = list(clean_args.get("evidence_ids") or [])
            known_ids = self.seen_evidence_ids | self.seen_rag_chunks
            unknown = [eid for eid in sup if eid not in known_ids]
            if sup and unknown:
                return {"ok": False, "error": f"Cited unknown or unretrieved evidence IDs: {unknown}"}
            if not self.run_id or not self.repo_manager.repo_exists(self.run_id):
                return {"ok": False, "error": "No isolated Git repository attached to validate candidate patch."}
            patch_obj = CodePatchProposal(
                file_path=str(clean_args.get("file_path", "")),
                field_path=str(clean_args.get("field_path", "")),
                expected_current_value=str(clean_args.get("expected_current_value", "")),
                proposed_value=str(clean_args.get("proposed_value", "")),
                expected_revision=str(clean_args.get("expected_revision", "")),
                evidence_ids=sup,
                rationale=str(clean_args.get("rationale", "")),
                additional_updates=list(clean_args.get("additional_updates") or []),
            )
            # Candidate validation verifies structural + invariant + behavioral improvement of the patch itself;
            # post-deployment verification evaluates live runtime conditions (including persistent/metastable faults).
            val = self.repo_manager.validate_candidate_patch(
                self.run_id,
                patch_obj,
                persistent_upstream_fault=False,
                metastable_retry_storm=False,
            )
            merged_proposal = {
                **clean_args,
                "disposition": "propose" if val.get("passed") else "needs_review",
                "patch_kind": val.get("patch_kind", "config"),
                "validation": val,
                "unified_diff": val.get("unified_diff", ""),
                "summary": clean_args.get("rationale") or val.get("reason", ""),
                "object_kind": clean_args.get("object_kind") or "Manifest",
                "object_name": clean_args.get("object_name") or clean_args.get("file_path"),
                "field": val.get("resolved_field_path") or clean_args.get("field_path"),
                "previous_value": clean_args.get("expected_current_value"),
                "current_value": clean_args.get("proposed_value"),
                "change_id": clean_args.get("expected_revision"),
                "support_ids": sup,
            }
            if not val.get("passed"):
                return {
                    "ok": False,
                    "error": val.get("reason", "Candidate patch failed sandbox validation."),
                    "validation": val,
                    "proposal": merged_proposal,
                }
            return {"ok": True, "proposal": merged_proposal, "validation": val, "terminal": True}
        else:
            # Proposal tools validate cited evidence IDs (and retrieved RAG chunks) before accepting
            sup = list(clean_args.get("support_ids") or clean_args.get("evidence_ids") or [])
            known_ids = self.seen_evidence_ids | self.seen_rag_chunks
            unknown = [eid for eid in sup if eid not in known_ids]
            if sup and unknown:
                return {"ok": False, "error": f"Cited unknown or unretrieved evidence IDs: {unknown}"}
            return {"ok": True, "proposal": clean_args, "terminal": True}

        if isinstance(res, dict) and res.get("ok") is False:
            return res
        payload = {"ok": True, "items": res} if isinstance(res, list) else {"ok": True, "data": res}
        encoded = json.dumps(payload, default=str)
        if len(encoded.encode("utf-8")) > self.max_output_bytes:
            return {"ok": True, "truncated": True, "preview": encoded[: self.max_output_bytes]}
        return payload

    def _query_observations(self, kind: str | None, service: str | None, limit: int) -> list[dict[str, Any]]:
        lim = max(1, min(limit, 50))
        rows = self.store.list_observations(
            service=service,
            limit=lim,
            kind=kind,
            run_id=self.run_id,
            phase=self.phase,
            max_ts=self.sim_clock_utc,
        )
        sanitized: list[dict[str, Any]] = []
        for r in rows:
            p = dict(r["payload"])
            eid = str(p.get("evidence_id") or r["id"].split(":", 1)[-1])
            self.seen_evidence_ids.add(eid)
            sanitized.append(
                {
                    "evidence_id": eid,
                    "kind": r["kind"],
                    "service": r["service"],
                    "timestamp": r["timestamp"],
                    "payload": p,
                    "untrusted_data": True,
                }
            )
        return sanitized
