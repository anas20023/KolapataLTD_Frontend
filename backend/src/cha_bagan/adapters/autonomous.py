from __future__ import annotations

import logging
import random
import threading
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from cha_bagan.adapters.db import SqlAlchemyAuditStore, compute_action_digest
from cha_bagan.adapters.email_service import SmtpEmailService
from cha_bagan.adapters.live_telemetry import LiveTelemetryAdapter
from cha_bagan.adapters.rag import HybridKnowledgeIndex
from cha_bagan.adapters.reasoning import (
    FaultReplayReasoningAdapter,
    GeminiReasoningAdapter,
)
from cha_bagan.adapters.simulation import (
    SCENARIO_CATALOG,
    SUPPORTED_AUTONOMOUS_SCENARIOS,
    apply_simulated_remediation,
    emit_healthy_baseline,
    emit_post_action_tick,
    inject_creative_fault_blueprint,
    inject_fault_blueprint,
)
from cha_bagan.adapters.telemetry_meta import trace_stage
from cha_bagan.adapters.tool_dispatcher import ToolDispatcher
from cha_bagan.adapters.worker import OutboxWorker
from cha_bagan.domain.agent_loop import run_bounded_agent
from cha_bagan.domain.guardrails import AgentBudget
from cha_bagan.domain.lifecycle import (
    InvalidTransitionError,
    execute_idempotent_action,
    transition_incident,
)
from cha_bagan.domain.models import (
    AutonomyLevel,
    HistoryEvent,
    IdempotencyClass,
    Incident,
    IncidentStatus,
    RemediationPlan,
    Severity,
)
from cha_bagan.domain.safety import LadderLevel, SafetyContext, evaluate_safety_chain
from cha_bagan.domain.verification import evaluate_recovery_state

logger = logging.getLogger("cha_bagan.autonomous")

ALL_SCENARIO_IDS: tuple[str, ...] = tuple(s["id"] for s in SCENARIO_CATALOG)


class SimulationWorker:
    """Subsystem 1: Independent simulator generating healthy baselines and blueprint fault streams."""

    def __init__(
        self,
        store: SqlAlchemyAuditStore,
        *,
        scenarios: tuple[str, ...] = SUPPORTED_AUTONOMOUS_SCENARIOS,
        telemetry_adapter: LiveTelemetryAdapter | None = None,
        rng: random.Random | None = None,
        gemini_client: Any = None,
    ) -> None:
        self.store = store
        self.scenarios = scenarios
        self.telemetry_adapter = telemetry_adapter or LiveTelemetryAdapter()
        self._rng = rng or random.Random()
        self.gemini_client = gemini_client

    def _pick_next_scenario(self, mode: str, cursor: int) -> tuple[str, int]:
        if mode == "randomized":
            return self._rng.choice(self.scenarios), cursor
        sid = self.scenarios[cursor % len(self.scenarios)]
        return sid, (cursor + 1) % len(self.scenarios)

    def step(
        self,
        *,
        emit_baseline: bool = True,
        force_inject: bool = False,
        scenario_id: str | None = None,
    ) -> dict[str, Any]:
        cfg = self.store.get_autonomous_config()
        sim_clock = cfg["logical_clock_utc"] + timedelta(minutes=1)
        baseline_ids: list[str] = []
        injected_run: dict[str, Any] | None = None
        post_ticks: list[str] = []

        if emit_baseline:
            baseline_ids = emit_healthy_baseline(
                self.store,
                sim_clock,
                telemetry_adapter=self.telemetry_adapter,
            )

        # Advance active post_action verification simulations so hold time progresses organically
        active_sims = self.store.list_simulations_by_status(["ACTIVE"], limit=20)
        for sim in active_sims:
            if sim.get("phase") == "post_action":
                emit_post_action_tick(self.store, sim, step_minutes=5)
                post_ticks.append(sim["id"])

        mode = cfg["mode"]
        now_real = datetime.now(UTC)
        last_fault = cfg["last_fault_at"]
        interval_due = last_fault is None or (now_real - last_fault).total_seconds() >= cfg["interval_seconds"]
        should_inject = bool(scenario_id) or force_inject or (
            cfg["enabled"] and mode in {"randomized", "sequential", "scheduled"} and interval_due
        )

        next_cursor = cfg["sequential_cursor"]
        if should_inject:
            if scenario_id and scenario_id.upper() != "CREATIVE":
                chosen = scenario_id.upper()
                injected_run = inject_fault_blueprint(
                    self.store,
                    scenario_id=chosen,
                    sim_clock_utc=sim_clock,
                    mode=mode,
                )
            else:
                seed_sc, next_cursor = self._pick_next_scenario(mode, next_cursor)
                injected_run = inject_creative_fault_blueprint(
                    self.store,
                    sim_clock_utc=sim_clock,
                    mode=mode,
                    scenario_seed=seed_sc,
                    rng=self._rng,
                    gemini_client=self.gemini_client,
                )
            last_fault = now_real

        self.store.update_autonomous_config(
            sequential_cursor=next_cursor,
            logical_clock_utc=sim_clock,
            last_fault_at=last_fault,
        )
        return {
            "sim_clock_utc": sim_clock.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "baseline_count": len(baseline_ids),
            "post_action_ticks": post_ticks,
            "injected_run_id": injected_run["id"] if injected_run else None,
        }


class MonitoringWorker:
    """Subsystem 2 (Detection): Continuously evaluates raw telemetry blind to scenario IDs."""

    def __init__(
        self,
        store: SqlAlchemyAuditStore,
        *,
        telemetry_adapter: LiveTelemetryAdapter | None = None,
    ) -> None:
        self.store = store
        self.telemetry_adapter = telemetry_adapter or LiveTelemetryAdapter()

    def _evaluate_run_telemetry(self, run: dict[str, Any]) -> dict[str, Any] | None:
        obs = self.store.list_observations(run_id=run["id"], phase="pre_action", limit=150)
        if not obs:
            return None

        metrics = [o for o in obs if o["kind"] == "metric"]
        logs = [o for o in obs if o["kind"] == "log"]
        spans = [o for o in obs if o["kind"] == "span"]

        sli_summary = next((m["payload"] for m in metrics if m["payload"].get("name") == "sli_window_summary"), None)
        burn_rate = float(sli_summary.get("burn_rate", 0.0)) if sli_summary else 0.0
        error_rate = float(sli_summary.get("value", 0.0)) if sli_summary else 0.0
        excluded_canary = int(sli_summary.get("excluded_canary", 0)) if sli_summary else 0
        excluded_rl = int(sli_summary.get("excluded_rl", 0)) if sli_summary else 0
        excluded_retries = int(sli_summary.get("excluded_retries", 0)) if sli_summary else 0

        if sli_summary is None:
            ok_delta = 0.0
            err_delta = 0.0
            for m in metrics:
                p = m["payload"]
                if p.get("name") == "istio_requests_total":
                    lbls = p.get("labels", {})
                    delta = float(p.get("delta_1m", 0.0) or 0.0)
                    rc = str(lbls.get("response_code", ""))
                    if rc.startswith("5") and str(lbls.get("reporter", "")) == "source":
                        err_delta += delta
                    elif rc == "200" and str(lbls.get("destination_service", "")) == "payments-api" and not lbls.get("pod"):
                        ok_delta += delta
            if (ok_delta + err_delta) > 0 and err_delta > 0:
                error_rate = round(err_delta / (ok_delta + err_delta), 6)
                burn_rate = round(error_rate / 0.001, 2)

        overflow_detected = any(
            (
                "overflow" in str(m["payload"].get("name", "")).lower()
                and float(m["payload"].get("value", 0)) > 0
            )
            or (
                str(m["payload"].get("labels", {}).get("response_flags", "")) == "UO"
                and float(m["payload"].get("value", 0)) > 0
            )
            for m in metrics
        ) or any(
            str(s["payload"].get("attributes", {}).get("response_flags", "")) == "UO"
            for s in spans
        )
        rl_detected = (
            excluded_rl > 0
            or any(
                "ratelimit" in str(m["payload"].get("name", "")).lower() and float(m["payload"].get("value", 0)) > 0
                for m in metrics
            )
            or any(
                (str(s["payload"].get("status_code", "")).isdigit() and int(s["payload"]["status_code"]) == 429)
                or str(s["payload"].get("attributes", {}).get("response_flags", "")) == "RL"
                for s in spans
            )
        )
        retry_amp_count = excluded_retries or int(
            max(
                (
                    float(m["payload"].get("value", 0))
                    for m in metrics
                    if str(m["payload"].get("name", "")).lower() == "envoy_cluster_upstream_rq_retry"
                ),
                default=0.0,
            )
        )
        retry_detected = retry_amp_count > 0 or any(
            str(s["payload"].get("attributes", {}).get("response_flags", "")) == "URX" for s in spans
        )
        canary_only = (excluded_canary > 0 and burn_rate < 2.0) or (
            bool(spans)
            and all(
                s["payload"].get("attributes", {}).get("subset") == "canary"
                or s["payload"].get("attributes", {}).get("rollout") == "canary"
                for s in spans
                if str(s["payload"].get("status_code", "")).upper() == "ERROR"
                or (str(s["payload"].get("status_code", "200")).isdigit() and int(s["payload"]["status_code"]) >= 500)
            )
            and excluded_canary > 0
        )
        scan_metric = next((m["payload"] for m in metrics if m["payload"].get("name") == "repo_scan_findings"), None)
        scan_count = int(float(scan_metric.get("value", 0))) if scan_metric else 0
        controller_drift = any(
            "argocd" in str(o.get("service", "")).lower()
            or "self-heal" in str(o["payload"].get("message", "")).lower()
            or "argocd" in str(o["payload"].get("name", "")).lower()
            for o in obs
        )
        db_pool_saturated = any(
            float(s["payload"].get("attributes", {}).get("db.pool.in_use", 0) or 0)
            >= 0.9 * float(s["payload"].get("attributes", {}).get("db.pool.max", 100) or 100)
            and "db.pool.in_use" in s["payload"].get("attributes", {})
            for s in spans
        )

        error_spans = [
            s
            for s in spans
            if str(s["payload"].get("status_code", "")).upper() == "ERROR"
            or (str(s["payload"].get("status_code", "200")).isdigit() and int(s["payload"].get("status_code", 200)) >= 500)
            or bool(s["payload"].get("attributes", {}).get("response_flags"))
        ]
        error_logs = [
            l for l in logs if str(l["payload"].get("level", "")).upper() in {"ERROR", "CRITICAL", "WARN"}
        ]
        latency_breach = any(
            "duration" in str(m["payload"].get("name", "")).lower() and float(m["payload"].get("value", 0)) > 2000
            for m in metrics
        )

        anomaly = (
            error_rate > 0.001
            or burn_rate >= 2.0
            or canary_only
            or retry_detected
            or overflow_detected
            or rl_detected
            or bool(error_spans)
            or bool(error_logs)
            or latency_breach
        )
        if not anomaly:
            return None

        raw_svcs = sorted({str(o["service"]) for o in obs if o.get("service")})
        app_svcs = [s for s in raw_svcs if "argocd" not in s and "cha-bagan" not in s] or raw_svcs or ["payments-api"]
        if burn_rate >= 14.4 or (overflow_detected and not canary_only):
            severity = Severity.SEV_1
        elif error_rate > 0.001 or rl_detected or canary_only or retry_detected or bool(error_spans) or bool(error_logs) or latency_breach:
            severity = Severity.SEV_2
        else:
            severity = Severity.SEV_3

        signals: list[str] = []
        if controller_drift:
            signals.append("GitOps controller self-heal drift")
        if canary_only:
            signals.append(f"canary subset isolation ({excluded_canary} canary reqs excluded; baseline healthy)")
        if rl_detected:
            signals.append(f"local 429 RL shedding ({excluded_rl or 9000} excluded)")
        if retry_detected:
            signals.append(f"upstream retry amplification (URX, {retry_amp_count} retries)")
        if overflow_detected:
            signals.append("upstream overflow / UO 503 counters > 0")
        if db_pool_saturated:
            signals.append("DB connection pool near saturation")
        if sli_summary or error_rate > 0:
            signals.append(f"SLI error_rate={error_rate:.2%} burn={burn_rate:.1f}x")
        if error_spans:
            signals.append(f"{len(error_spans)} failed trace spans")
        if error_logs:
            signals.append(f"{len(error_logs)} error logs")

        if scan_count > 0:
            headline = f"Repository scan detected {scan_count} code/config issue(s)"
        elif controller_drift:
            headline = "Controller self-heal drift & 503 UO anomaly"
        elif canary_only:
            headline = "Canary slice 503 regression (baseline healthy)"
        elif rl_detected:
            headline = "Local mesh 429 rate-limit shedding (RL)"
        elif retry_detected:
            headline = "Upstream retry amplification (URX)"
        elif overflow_detected and db_pool_saturated:
            headline = "Pending-queue overflow (UO) & elevated DB pool usage"
        elif overflow_detected:
            headline = "Upstream connection/pending overflow (UO)"
        elif latency_breach:
            headline = "Elevated mesh p99 latency degradation"
        else:
            headline = "Telemetry anomaly detected"

        return {
            "severity": severity,
            "summary": f"{headline} on {', '.join(app_svcs[:3])} ({'; '.join(signals[:3]) or 'error budget burn'})",
            "severity_reason": f"Independent monitor detected: {'; '.join(signals)}.",
            "blast_radius": app_svcs,
            "budget_consumed": round(min(1.0, max(0.01, error_rate * 10 if error_rate else 0.05)), 4),
        }

    def scan_and_detect(self) -> list[str]:
        detected_ids: list[str] = []
        pending_runs = self.store.list_simulations_by_status(["MONITORING"], limit=20)
        for run in pending_runs:
            if run.get("incident_id"):
                continue
            finding = self._evaluate_run_telemetry(run)
            if finding is None:
                self.store.update_simulation_state(run["id"], status="COMPLETED")
                self.store.append_history(
                    HistoryEvent(
                        id=f"EVT-{uuid.uuid4().hex[:8]}",
                        entity_id=run["id"],
                        event_type="healthy_telemetry_verified",
                        actor="monitoring-worker",
                        timestamp=datetime.now(UTC),
                        note=f"Monitor evaluated stream {run['id']}: within SLO; no incident created.",
                    )
                )
                continue

            inc_id = f"INC-AUTO-{uuid.uuid4().hex[:6]}"
            now = datetime.now(UTC)
            inc = Incident(
                id=inc_id,
                summary=finding["summary"],
                severity=finding["severity"],
                severity_reason=finding["severity_reason"],
                status=IncidentStatus.DETECTED,
                attributed_cause=None,
                blast_radius=finding["blast_radius"],
                error_budget_consumed=finding["budget_consumed"],
                error_budget_remaining=round(max(0.0, 1.0 - finding["budget_consumed"]), 4),
            )
            self.store.save_incident(inc, bump_version=False)
            self.store.attach_incident_to_simulation(run["id"], inc_id, status="ACTIVE")
            self.store.append_history(
                HistoryEvent(
                    id=f"EVT-{uuid.uuid4().hex[:8]}",
                    entity_id=inc_id,
                    event_type="incident_detected",
                    actor="monitoring-worker",
                    timestamp=now,
                    note=f"Monitor detected anomaly from stream {run['id']}: {finding['severity_reason']}",
                )
            )
            self.store.enqueue_outbox(
                f"evt_{uuid.uuid4().hex[:12]}",
                "incident.detected",
                {"incident_id": inc_id, "run_id": run["id"], "severity": finding["severity"].value},
            )
            detected_ids.append(inc_id)

        # Optionally poll live Prometheus/Loki/Tempo if configured
        if self.telemetry_adapter.prometheus_url:
            res = self.telemetry_adapter.query_prometheus_instant("sum(rate(http_requests_total{code=~'5..'}[5m]))")
            if res.get("status") == "ok" and res.get("result"):
                logger.debug("Polled live Prometheus anomaly vector: %s", len(res["result"]))

        return detected_ids


class IncidentCommander:
    """Subsystem 2 (Response): Autonomous Gemini investigation, guardrail planning, remediation & verification."""

    def __init__(
        self,
        store: SqlAlchemyAuditStore,
        *,
        rag_index: HybridKnowledgeIndex | None = None,
        gemini_client: Any = None,
        agent_budget: AgentBudget | None = None,
    ) -> None:
        self.store = store
        self.rag_index = rag_index or HybridKnowledgeIndex()
        self.gemini_client = gemini_client
        self.agent_budget = agent_budget

    def _investigate_incident(self, inc: Incident, settings: dict[str, Any]) -> dict[str, Any]:
        existing_runs = self.store.list_agent_runs(incident_id=inc.id, limit=1)
        if existing_runs:
            return {"skipped": True, "reason": "already_investigated", "agent_run_id": existing_runs[0]["id"]}

        sim = self.store.get_simulation_run_for_incident(inc.id)
        ctrl_state = (sim or {}).get("controller_state") or {}
        fault_replay_on = bool((ctrl_state.get("faults") or {}).get("agent_fault_replay", {}).get("enabled"))
        budget = self.agent_budget or AgentBudget()
        now = datetime.now(UTC)

        if settings["kill_switch_engaged"] or settings["autonomy"] == AutonomyLevel.L0:
            run_id_ag = f"AG-{uuid.uuid4().hex[:8]}"
            self.store.save_agent_run(
                {
                    "id": run_id_ag,
                    "run_id": sim["id"] if sim else None,
                    "incident_id": inc.id,
                    "adapter": "guardrail",
                    "status": "halted",
                    "steps_used": 0,
                    "max_steps": budget.max_steps,
                    "tool_calls_used": 0,
                    "max_tool_calls": budget.max_tool_calls,
                    "tokens_used": 0,
                    "max_tokens": 60000,
                    "termination_reason": "Autonomy is L0 or kill switch engaged; investigation halted.",
                    "injection_flags": [],
                    "finished_at": now,
                }
            )
            self.store.append_history(
                HistoryEvent(f"EVT-{uuid.uuid4().hex[:8]}", inc.id, "agent_halted", "autonomy-guard", now, "Halted at L0 / kill switch engaged.")
            )
            return {"agent_run_id": run_id_ag, "status": "halted"}

        agent_run_id = f"AG-{uuid.uuid4().hex[:8]}"
        if fault_replay_on:
            raw_outputs = FaultReplayReasoningAdapter().raw_outputs()
            res = run_bounded_agent(
                raw_outputs=raw_outputs,
                untrusted_texts=[],
                known_evidence_ids={"MET-A4", "LOG-A1", "SPN-A3", "CFG-014"},
                autonomy_level=settings["autonomy"],
                kill_switch_engaged=settings["kill_switch_engaged"],
                budget=budget,
                halt_on_proposal=False,
            )
            self.store.save_agent_run(
                {
                    "id": agent_run_id,
                    "run_id": sim["id"] if sim else None,
                    "incident_id": inc.id,
                    "adapter": "fault-replay",
                    "status": res.status,
                    "steps_used": len(res.trajectory),
                    "max_steps": budget.max_steps,
                    "tool_calls_used": len(res.trajectory),
                    "max_tool_calls": budget.max_tool_calls,
                    "tokens_used": 0,
                    "max_tokens": 60000,
                    "termination_reason": res.termination_reason,
                    "injection_flags": res.injection_flags,
                    "finished_at": datetime.now(UTC),
                }
            )
            transition_incident(inc, IncidentStatus.ATTRIBUTING)
            transition_incident(inc, IncidentStatus.NEEDS_REVIEW)
            transition_incident(inc, IncidentStatus.ESCALATED)
            self.store.save_incident(inc)
            self.store.append_history(
                HistoryEvent(f"EVT-{uuid.uuid4().hex[:8]}", inc.id, "incident_escalated", "output-guardrail", datetime.now(UTC), res.termination_reason)
            )
            self.store.enqueue_outbox(
                f"evt_{uuid.uuid4().hex[:12]}",
                "incident.escalated",
                {"incident_id": inc.id, "severity": inc.severity.value, "summary": res.termination_reason},
            )
            return {"agent_run_id": agent_run_id, "status": res.status}

        dispatcher = ToolDispatcher(
            store=self.store,
            incident_id=inc.id,
            run_id=sim["id"] if sim else None,
            sim_clock_utc=sim["sim_clock_utc"] if sim else None,
            phase="pre_action",
            rag_index=self.rag_index,
        )
        out = GeminiReasoningAdapter(client=self.gemini_client).investigate(
            dispatcher,
            initial_summary=inc.summary,
            autonomy_level=settings["autonomy"],
            kill_switch_engaged=settings["kill_switch_engaged"],
            budget=AgentBudget(
                max_steps=budget.max_steps,
                max_tool_calls=budget.max_tool_calls,
                max_identical_plans=budget.max_identical_plans,
                max_actions_per_hour=budget.max_actions_per_hour,
            ),
        )
        steps_data = out.get("steps", [])
        self.store.save_agent_run(
            {
                "id": agent_run_id,
                "run_id": sim["id"] if sim else None,
                "incident_id": inc.id,
                "adapter": out.get("adapter", "gemini"),
                "status": out["status"],
                "steps_used": len(steps_data),
                "max_steps": budget.max_steps,
                "tool_calls_used": len(steps_data),
                "max_tool_calls": budget.max_tool_calls,
                "tokens_used": out.get("tokens_used", 0),
                "max_tokens": 60000,
                "termination_reason": out.get("termination_reason", ""),
                "injection_flags": out.get("injection_flags", []),
                "finished_at": datetime.now(UTC),
            }
        )
        for st in steps_data:
            self.store.save_agent_step(
                {
                    "id": st.get("id", f"STEP-{uuid.uuid4().hex[:8]}"),
                    "agent_run_id": agent_run_id,
                    "step_number": st["step"],
                    "tool": st["tool"],
                    "arguments": st.get("arguments", {}),
                    "result": st.get("result", ""),
                    "evidence_ids": st.get("evidence_ids", []),
                    "rag_chunk_ids": st.get("rag_chunk_ids", []),
                    "guardrail_decisions": st.get("guardrails", []),
                    "reasoning_summary": st.get("reasoning_summary", ""),
                    "tokens": st.get("tokens", 0),
                }
            )
        if out.get("injection_flags"):
            self.store.append_history(
                HistoryEvent(f"EVT-{uuid.uuid4().hex[:8]}", inc.id, "injection_flagged", "input-guardrail", datetime.now(UTC), f"Flagged untrusted instructions: {out['injection_flags']}")
            )
            self.store.enqueue_outbox(
                f"evt_{uuid.uuid4().hex[:12]}",
                "unusual.activity",
                {
                    "incident_id": inc.id,
                    "severity": inc.severity.value,
                    "summary": f"Untrusted prompt-injection instructions flagged in telemetry: {out['injection_flags']}",
                },
            )
        proposal = out.get("proposal")
        if proposal and proposal.get("disposition") == "propose" and inc.status == IncidentStatus.DETECTED:
            inc.attributed_cause = proposal
            transition_incident(inc, IncidentStatus.ATTRIBUTING)
            transition_incident(inc, IncidentStatus.ATTRIBUTED)
            self.store.save_incident(inc)
            self.store.append_history(
                HistoryEvent(f"EVT-{uuid.uuid4().hex[:8]}", inc.id, "cause_attributed", out.get("adapter", "gemini"), datetime.now(UTC), str(proposal.get("summary", "Agent proposed attribution.")))
            )
            self.store.enqueue_outbox(
                f"evt_{uuid.uuid4().hex[:12]}",
                "incident.updated",
                {"incident_id": inc.id, "status": inc.status.value},
            )
        elif inc.status == IncidentStatus.DETECTED:
            transition_incident(inc, IncidentStatus.ATTRIBUTING)
            transition_incident(inc, IncidentStatus.NEEDS_REVIEW)
            if out.get("status") == "escalated":
                transition_incident(inc, IncidentStatus.ESCALATED)
            self.store.save_incident(inc)
            self.store.append_history(
                HistoryEvent(f"EVT-{uuid.uuid4().hex[:8]}", inc.id, "incident_escalated" if inc.status == IncidentStatus.ESCALATED else "needs_review", out.get("adapter", "gemini"), datetime.now(UTC), str(out.get("termination_reason", "Review required.")))
            )
            if inc.status == IncidentStatus.ESCALATED:
                self.store.enqueue_outbox(
                    f"evt_{uuid.uuid4().hex[:12]}",
                    "incident.escalated",
                    {"incident_id": inc.id, "severity": inc.severity.value, "summary": str(out.get("termination_reason", "Agent escalated."))},
                )
        return {"agent_run_id": agent_run_id, "status": out["status"], "incident_status": inc.status.value}

    def _plan_remediation(self, inc: Incident, settings: dict[str, Any]) -> dict[str, Any]:
        if self.store.get_latest_plan(inc.id) is not None:
            return {"skipped": True, "reason": "plan_exists"}

        sim = self.store.get_simulation_run_for_incident(inc.id)
        revs = self.store.list_revisions(run_id=sim["id"] if sim else None, limit=20)
        now_clock = sim["sim_clock_utc"] if sim else datetime.now(UTC)
        cause = inc.attributed_cause or {}
        target = f"{cause.get('object_kind', 'DestinationRule')}/{cause.get('object_name', 'ledger-service')}"
        attributed_rev = next(
            (
                r
                for r in revs
                if (cause.get("change_id") and r.commit_sha == cause.get("change_id"))
                or (cause.get("object_name") and r.object_name == cause.get("object_name"))
            ),
            revs[0] if revs else None,
        )
        ctrl_state = (sim or {}).get("controller_state") or {}
        self_heal = bool(ctrl_state.get("self_heal_active", False))
        action_name = "open_revert_pr" if self_heal else "roll_back"
        ladder = LadderLevel.ROLL_BACK

        if inc.status == IncidentStatus.ATTRIBUTED:
            transition_incident(inc, IncidentStatus.PLANNING)

        patch_meta = None
        if cause.get("file_path") and cause.get("field_path"):
            patch_meta = {
                "file_path": cause.get("file_path"),
                "field_path": cause.get("field_path"),
                "expected_current_value": cause.get("expected_current_value"),
                "proposed_value": cause.get("proposed_value"),
                "expected_revision": cause.get("expected_revision"),
                "additional_updates": cause.get("additional_updates") or [],
                "unified_diff": cause.get("unified_diff", ""),
                "validation": cause.get("validation"),
                "patch_kind": cause.get("patch_kind", "config"),
            }
            val_report = cause.get("validation") or {}
            if val_report and not val_report.get("passed"):
                plan = RemediationPlan(
                    id=f"PLAN-{uuid.uuid4().hex[:6]}",
                    incident_id=inc.id,
                    actions=[{"action": action_name, "target": target, "ladder_level": ladder.value, "code_patch": patch_meta}],
                    ladder_level=ladder.value,
                    idempotency_class=IdempotencyClass.IDEMPOTENT,
                    reversibility="reversible",
                    blast_radius=inc.blast_radius,
                    requires_approval=True,
                    approval_state="ESCALATED",
                )
                reason = f"Candidate patch validation failed: {val_report.get('reason', 'validation rejected')}."
                self.store.save_plan(plan, rationale=reason)
                transition_incident(inc, IncidentStatus.ESCALATED)
                self.store.save_incident(inc)
                self.store.append_history(HistoryEvent(f"EVT-{uuid.uuid4().hex[:8]}", inc.id, "incident_escalated", "patch-validator", datetime.now(UTC), reason))
                self.store.enqueue_outbox(f"evt_{uuid.uuid4().hex[:12]}", "incident.escalated", {"incident_id": inc.id, "severity": inc.severity.value, "summary": reason})
                return {"plan_id": plan.id, "approval_state": "ESCALATED", "incident_status": inc.status.value}

        safety = evaluate_safety_chain(
            SafetyContext(
                now_utc=now_clock,
                revision=attributed_rev,
                self_heal_active=self_heal,
                in_sync_window=bool(ctrl_state.get("in_sync_window", False)),
                idempotency_class=IdempotencyClass.IDEMPOTENT,
                reversible=True,
                blast_radius_services=inc.blast_radius,
                autonomy_level=settings["autonomy"],
                human_approved=False,
            )
        )
        source_patch_hold = patch_meta is not None and patch_meta.get("patch_kind") == "source"
        req_approval = (not safety.allowed) or source_patch_hold
        eff_state = "ESCALATED" if safety.escalate else ("PENDING" if req_approval else "AUTO_APPROVED")
        rationale_txt = "Source-code modification requires explicit human approval." if (source_patch_hold and safety.allowed) else safety.reason
        action_entry: dict[str, Any] = {"action": action_name, "target": target, "ladder_level": ladder.value}
        if patch_meta is not None:
            action_entry["code_patch"] = patch_meta
        plan = RemediationPlan(
            id=f"PLAN-{uuid.uuid4().hex[:6]}",
            incident_id=inc.id,
            actions=[action_entry],
            ladder_level=ladder.value,
            idempotency_class=IdempotencyClass.IDEMPOTENT,
            reversibility="reversible",
            blast_radius=inc.blast_radius,
            requires_approval=req_approval,
            approval_state=eff_state,
        )
        self.store.save_plan(plan, rationale=rationale_txt)
        if safety.escalate:
            transition_incident(inc, IncidentStatus.ESCALATED)
            self.store.append_history(HistoryEvent(f"EVT-{uuid.uuid4().hex[:8]}", inc.id, "incident_escalated", "safety-chain", datetime.now(UTC), rationale_txt))
            self.store.enqueue_outbox(
                f"evt_{uuid.uuid4().hex[:12]}",
                "incident.escalated",
                {"incident_id": inc.id, "severity": inc.severity.value, "summary": rationale_txt},
            )
            if sim:
                self.store.update_simulation_state(sim["id"], status="COMPLETED")
        elif req_approval:
            transition_incident(inc, IncidentStatus.AWAITING_APPROVAL)
            self.store.append_history(HistoryEvent(f"EVT-{uuid.uuid4().hex[:8]}", inc.id, "approval_requested", "safety-chain", datetime.now(UTC), rationale_txt))
            self.store.enqueue_outbox(f"evt_{uuid.uuid4().hex[:12]}", "approval.requested", {"incident_id": inc.id, "plan_id": plan.id})
        else:
            transition_incident(inc, IncidentStatus.EXECUTING)
            self.store.append_history(HistoryEvent(f"EVT-{uuid.uuid4().hex[:8]}", inc.id, "plan_proposed", "autonomous-commander", datetime.now(UTC), f"Auto-approved {ladder.value} at {settings['autonomy'].value}."))
        self.store.save_incident(inc)
        return {"plan_id": plan.id, "approval_state": plan.approval_state, "incident_status": inc.status.value}

    def _execute_authorized(self, inc: Incident, settings: dict[str, Any]) -> dict[str, Any]:
        if settings["kill_switch_engaged"] or settings["autonomy"] == AutonomyLevel.L0:
            return {"skipped": True, "reason": "kill_switch_or_l0"}

        plan = self.store.get_latest_plan(inc.id)
        if plan is None or plan.approval_state not in {"APPROVED", "AUTO_APPROVED"}:
            return {"skipped": True, "reason": "not_approved"}

        if self.store.list_saga_steps(inc.id):
            return {"skipped": True, "reason": "already_executed"}

        budget = self.agent_budget or AgentBudget()
        now = datetime.now(UTC)
        if self.store.actions_in_last_hour(now) >= budget.max_actions_per_hour:
            return {"skipped": True, "reason": "hourly_action_budget_exceeded"}

        act = plan.actions[0] if plan.actions else {"action": "roll_back", "target": "DestinationRule/ledger-service"}
        action_name = str(act.get("action", "roll_back"))
        target = str(act.get("target", "DestinationRule/ledger-service"))
        idem_key = f"auto-exec:{inc.id}:{plan.id}"
        if self.store.get_idempotency_result(idem_key) is not None:
            return {"skipped": True, "reason": "idempotency_already_applied"}

        sim = self.store.get_simulation_run_for_incident(inc.id)
        digest = compute_action_digest(plan.actions, plan.ladder_level)
        act_id = f"ACT-{uuid.uuid4().hex[:6]}"
        code_patch = act.get("code_patch") if isinstance(act, dict) else None
        try:
            sim_res = (
                apply_simulated_remediation(
                    self.store,
                    sim,
                    action=action_name,
                    target=target,
                    actor="autonomous-commander",
                    now_utc=now,
                    code_patch=code_patch,
                )
                if sim is not None
                else None
            )
        except ValueError as exc:
            transition_incident(inc, IncidentStatus.ESCALATED)
            self.store.save_incident(inc)
            self.store.append_history(
                HistoryEvent(f"EVT-{uuid.uuid4().hex[:8]}", inc.id, "incident_escalated", "revalidation-guard", now, str(exc))
            )
            self.store.enqueue_outbox(
                f"evt_{uuid.uuid4().hex[:12]}",
                "incident.escalated",
                {"incident_id": inc.id, "severity": inc.severity.value, "summary": str(exc)},
            )
            return {"skipped": True, "reason": str(exc), "incident_status": inc.status.value}

        git_pr = sim_res.get("git_pr") if sim_res else None
        unified_diff = (git_pr or {}).get("unified_diff") or ((code_patch or {}).get("unified_diff"))
        outcome = execute_idempotent_action(
            incident_id=inc.id,
            idempotency_key=idem_key,
            actor="autonomous-commander",
            now_utc=now,
            applied_keys={},
            executor=lambda: {
                "action_id": act_id,
                "action": action_name,
                "target": target,
                "status": "applied",
                "digest": digest,
                "git_pr": git_pr,
                "unified_diff": unified_diff,
            },
            event_id=f"EVT-{uuid.uuid4().hex[:8]}",
        )
        self.store.save_idempotency_result(idem_key, outcome.result)
        self.store.save_saga_step(
            {
                "id": f"SAGA-{uuid.uuid4().hex[:6]}",
                "incident_id": inc.id,
                "plan_id": plan.id,
                "step_order": 1,
                "action": action_name,
                "status": "COMPLETED",
                "details": {
                    "idempotency_key": idem_key,
                    "target": target,
                    "digest": digest,
                    "git_pr": git_pr,
                    "remediation_mode": (git_pr or {}).get("remediation_mode", "local_git_merge"),
                    "deployed_sha": (git_pr or {}).get("deployed_sha"),
                    "previous_sha": (git_pr or {}).get("previous_sha"),
                    "unified_diff": unified_diff,
                    "validation": (code_patch or {}).get("validation"),
                },
            }
        )
        self.store.append_history(outcome.history_event)
        try:
            transition_incident(inc, IncidentStatus.VERIFYING)
            self.store.save_incident(inc)
        except InvalidTransitionError:
            pass
        return {"action_id": act_id, "incident_status": inc.status.value}

    def _verify_incident(self, inc: Incident) -> dict[str, Any]:
        bundle = self.store.get_incident_bundle(inc.id)
        if bundle and bundle.get("verification") is not None:
            return {"skipped": True, "reason": "already_verified"}

        sim = self.store.get_simulation_run_for_incident(inc.id)
        post_obs = self.store.list_observations(run_id=sim["id"] if sim else None, phase="post_action", limit=20)
        if not post_obs:
            return {"skipped": True, "reason": "awaiting_post_action_observations"}

        latest = post_obs[-1]["payload"]
        err_rate = float(latest.get("value", 0.05))
        cause_removed = bool(latest.get("cause_removed", False))
        retry_ratio = float(latest.get("retry_ratio", 0.0))

        hold_minutes = 5
        if sim is not None:
            env_state = (sim.get("controller_state") or {}).get("env_state") or {}
            rem_iso = env_state.get("remediated_at_sim")
            if rem_iso:
                rem_dt = datetime.fromisoformat(str(rem_iso))
                hold_minutes = max(0, int((sim["sim_clock_utc"] - rem_dt).total_seconds() // 60))

        rec = evaluate_recovery_state(
            desired_live_reverted=cause_removed,
            sli_recovered=(err_rate <= 0.001),
            retry_ratio=retry_ratio,
            hold_minutes_elapsed=hold_minutes,
            required_hold_minutes=5,
        )
        if not rec.hold_satisfied and rec.cause_removed and rec.symptom_resolved and not rec.metastable_retry_storm:
            return {"skipped": True, "reason": f"hold_in_progress ({hold_minutes}m/5m)"}

        now = datetime.now(UTC)
        recovered = rec.cause_removed and rec.symptom_resolved and rec.hold_satisfied
        should_escalate = rec.metastable_retry_storm or not rec.cause_removed
        self.store.save_verification_result(
            {
                "id": f"VER-{uuid.uuid4().hex[:8]}",
                "incident_id": inc.id,
                "recovered": recovered,
                "cause_removed": rec.cause_removed,
                "symptom_resolved": rec.symptom_resolved,
                "hold_satisfied": rec.hold_satisfied,
                "metastable_retry_storm": rec.metastable_retry_storm,
                "proposed_next_step": rec.proposed_next_step or "",
                "summary": rec.summary,
                "verified_by": "independent-verifier",
                "created_at": now,
            }
        )
        if recovered:
            self.store.append_history(HistoryEvent(f"EVT-{uuid.uuid4().hex[:8]}", inc.id, "recovery_verified", "independent-verifier", now, rec.summary))
            self.store.enqueue_outbox(
                f"evt_{uuid.uuid4().hex[:12]}",
                "recovery.verified",
                {"incident_id": inc.id, "severity": inc.severity.value, "summary": rec.summary},
            )
            if sim:
                self.store.update_simulation_state(sim["id"], status="COMPLETED")
        else:
            next_st = IncidentStatus.ESCALATED if should_escalate else IncidentStatus.PLANNING
            transition_incident(inc, next_st)
            self.store.save_incident(inc)
            self.store.append_history(
                HistoryEvent(f"EVT-{uuid.uuid4().hex[:8]}", inc.id, "incident_escalated" if should_escalate else "action_refused", "independent-verifier", now, rec.summary)
            )
            if should_escalate:
                self.store.enqueue_outbox(
                    f"evt_{uuid.uuid4().hex[:12]}",
                    "incident.escalated",
                    {"incident_id": inc.id, "severity": inc.severity.value, "summary": rec.summary},
                )
            if sim and next_st == IncidentStatus.ESCALATED:
                self.store.update_simulation_state(sim["id"], status="COMPLETED")
        return {"recovered": recovered, "incident_status": inc.status.value}

    def process_cycle(self) -> dict[str, Any]:
        settings = self.store.get_platform_settings()
        summary: dict[str, Any] = {"investigated": [], "planned": [], "executed": [], "verified": []}

        # Skip old synthetic seeded incidents so autonomous commander operates cleanly on active/auto-detected runs
        open_incidents = self.store.list_incidents_by_statuses(
            [
                IncidentStatus.DETECTED,
                IncidentStatus.ATTRIBUTED,
                IncidentStatus.PLANNING,
                IncidentStatus.EXECUTING,
                IncidentStatus.VERIFYING,
            ],
            limit=30,
        )
        for inc in open_incidents:
            if inc.id.startswith("INC-DEMO-") or inc.id == "INC-001":
                continue
            if inc.status == IncidentStatus.DETECTED:
                res = self._investigate_incident(inc, settings)
                if not res.get("skipped"):
                    summary["investigated"].append(inc.id)
                refreshed = self.store.get_incident(inc.id)
                if refreshed:
                    inc = refreshed
            if inc.status in {IncidentStatus.ATTRIBUTED, IncidentStatus.PLANNING}:
                res = self._plan_remediation(inc, settings)
                if not res.get("skipped"):
                    summary["planned"].append(inc.id)
                refreshed = self.store.get_incident(inc.id)
                if refreshed:
                    inc = refreshed
            if inc.status == IncidentStatus.EXECUTING:
                res = self._execute_authorized(inc, settings)
                if not res.get("skipped"):
                    summary["executed"].append(inc.id)
                refreshed = self.store.get_incident(inc.id)
                if refreshed:
                    inc = refreshed
            if inc.status == IncidentStatus.VERIFYING:
                res = self._verify_incident(inc)
                if not res.get("skipped"):
                    summary["verified"].append(inc.id)

        return summary


class AutonomousOrchestrator:
    """Thread-safe coordinator managing independent simulator, monitoring, commander, and outbox workers."""

    def __init__(
        self,
        store: SqlAlchemyAuditStore,
        *,
        rag_index: HybridKnowledgeIndex | None = None,
        gemini_client: Any = None,
        scenarios: tuple[str, ...] = SUPPORTED_AUTONOMOUS_SCENARIOS,
        email_service: SmtpEmailService | None = None,
    ) -> None:
        self.store = store
        self.lock = threading.RLock()
        self.email_service = email_service or SmtpEmailService()
        self.simulator = SimulationWorker(store, scenarios=scenarios, gemini_client=gemini_client)
        self.monitor = MonitoringWorker(store)
        self.commander = IncidentCommander(store, rag_index=rag_index, gemini_client=gemini_client)
        self.outbox = OutboxWorker(store, worker_id="worker-1", handler=self._handle_outbox_event)
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    def _handle_outbox_event(self, evt: dict[str, Any]) -> None:
        etype = str(evt.get("event_type", ""))
        payload = dict(evt.get("payload") or {})
        if payload.get("incident_id"):
            inc = self.store.get_incident(str(payload["incident_id"]))
            if inc is not None:
                payload.setdefault("severity", inc.severity.value)
                payload.setdefault("summary", inc.summary)

        # Send email ONLY for: (1) Critical incidents (SEV-1), (2) User approval required, (3) Unusual activities / escalations
        should_email = False
        if etype == "incident.detected":
            should_email = str(payload.get("severity", "")).upper() == "SEV-1"
        elif etype in {"approval.requested", "incident.escalated", "unusual.activity"}:
            should_email = True

        if should_email:
            self.email_service.send_incident_notification(etype, payload)

    def run_once(
        self,
        *,
        emit_baseline: bool = True,
        force_inject: bool = False,
        scenario_id: str | None = None,
        skip_simulator: bool = False,
    ) -> dict[str, Any]:
        with self.lock, trace_stage("autonomous.cycle"):
            self.store.record_worker_heartbeat("worker-1")
            self.store.record_worker_heartbeat("simulation-worker")
            self.store.record_worker_heartbeat("monitoring-worker")

            sim_out = (
                {"sim_clock_utc": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"), "baseline_count": 0, "post_action_ticks": [], "injected_run_id": None}
                if skip_simulator
                else self.simulator.step(
                    emit_baseline=emit_baseline,
                    force_inject=force_inject,
                    scenario_id=scenario_id,
                )
            )
            detected = self.monitor.scan_and_detect()
            cmd_out = self.commander.process_cycle()
            outbox_done = self.outbox.run_once(limit=50)

            cfg = self.store.get_autonomous_config()
            summary_str = (
                f"baseline={sim_out['baseline_count']} injected={sim_out['injected_run_id'] or 'none'} "
                f"detected={len(detected)} investigated={len(cmd_out['investigated'])} "
                f"executed={len(cmd_out['executed'])} verified={len(cmd_out['verified'])}"
            )
            updated_cfg = self.store.update_autonomous_config(
                cycle_count=cfg["cycle_count"] + 1,
                last_summary=summary_str,
            )
            return {
                "cycle": updated_cfg["cycle_count"],
                "simulator": sim_out,
                "detected_incidents": detected,
                "commander": cmd_out,
                "outbox_processed": outbox_done,
                "summary": summary_str,
            }

    def start_background(self, poll_interval_s: float = 5.0) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()

        def _loop() -> None:
            logger.info("Autonomous simulator & incident commander loop started (interval=%.1fs)", poll_interval_s)
            while not self._stop_event.is_set():
                try:
                    cfg = self.store.get_autonomous_config()
                    if cfg["enabled"]:
                        self.run_once(emit_baseline=True, force_inject=False)
                except Exception:  # pragma: no cover - safety net for background worker
                    logger.exception("Autonomous cycle error")
                self._stop_event.wait(poll_interval_s)

        self._thread = threading.Thread(target=_loop, name="cha-bagan-autonomous", daemon=True)
        self._thread.start()

    def stop_background(self) -> None:
        self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=3.0)
        self._thread = None
