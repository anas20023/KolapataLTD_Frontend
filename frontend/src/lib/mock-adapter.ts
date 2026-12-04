import { ApiError, type ApiFetchOptions } from "@/lib/api";
import {
  MOCK_AGENT_RUNS,
  MOCK_ALERTS,
  MOCK_APPROVALS,
  MOCK_HISTORY,
  MOCK_INCIDENTS,
  MOCK_OBSERVATIONS,
  MOCK_PLATFORM_STATUS,
  MOCK_REVISIONS,
  MOCK_SCENARIOS,
  MOCK_SERVICES,
  MOCK_SLOS,
  MOCK_TOPOLOGY,
} from "@/lib/mock-data";
import type { AutonomyLevel, IncidentDetailDto } from "@/types/api";

// Stateful in-memory copy for interactive mock mode mutations during development.
let incidentsState: IncidentDetailDto[] = structuredClone(MOCK_INCIDENTS);
let approvalsState = structuredClone(MOCK_APPROVALS);
let historyState = structuredClone(MOCK_HISTORY);
let platformState = structuredClone(MOCK_PLATFORM_STATUS);
const executedIdempotencyKeys = new Map<string, unknown>();

function parseUrl(path: string): { pathname: string; searchParams: URLSearchParams } {
  const url = new URL(path, "http://mock.local");
  const normalized = url.pathname.replace(/^\/api\/v1/, "") || "/";
  return { pathname: normalized, searchParams: url.searchParams };
}

export async function handleMockRequest<T>(
  path: string,
  options: ApiFetchOptions = {}
): Promise<T> {
  const method = options.method ?? "GET";
  const { pathname, searchParams } = parseUrl(path);

  if (method === "GET" && pathname === "/services") {
    return { items: MOCK_SERVICES, total: MOCK_SERVICES.length, next_cursor: null, source: "mock" } as T;
  }

  if (method === "GET" && pathname === "/slo") {
    return { items: MOCK_SLOS, total: MOCK_SLOS.length, next_cursor: null, source: "mock" } as T;
  }

  if (method === "GET" && pathname === "/observations") {
    const kind = searchParams.get("kind");
    const service = searchParams.get("service");
    const items = MOCK_OBSERVATIONS.filter(
      (item) => (!kind || item.kind === kind) && (!service || item.service === service)
    );
    return { items, total: items.length, next_cursor: null, source: "mock" } as T;
  }

  if (method === "GET" && pathname === "/incidents") {
    const severity = searchParams.get("severity");
    const status = searchParams.get("status");
    const service = searchParams.get("service");
    const items = incidentsState.filter(
      (inc) =>
        (!severity || inc.severity === severity) &&
        (!status || inc.status === status) &&
        (!service || inc.primary_service === service)
    );
    return { items, total: items.length, next_cursor: null, source: "mock" } as T;
  }

  if (method === "GET" && pathname.startsWith("/incidents/")) {
    const id = pathname.slice("/incidents/".length);
    const incident = incidentsState.find((i) => i.id === id);
    if (!incident) {
      throw new ApiError(404, {
        error: "INCIDENT_NOT_FOUND",
        message: `Incident ${id} was not found.`,
        detail: "Check the incident ID and retry.",
      });
    }
    return incident as T;
  }

  if (method === "GET" && pathname === "/revisions") {
    const source = searchParams.get("source");
    const items = MOCK_REVISIONS.filter((r) => !source || r.source === source);
    return { items, total: items.length, next_cursor: null, source: "mock" } as T;
  }

  if (method === "GET" && pathname.startsWith("/history/")) {
    const entityId = pathname.slice("/history/".length);
    const items = entityId === "all"
      ? historyState
      : historyState.filter((h) => h.entity_id === entityId);
    return { items, total: items.length, next_cursor: null, source: "mock" } as T;
  }

  if (method === "GET" && pathname === "/topology") {
    return MOCK_TOPOLOGY as T;
  }

  if (method === "GET" && pathname === "/approvals") {
    return { items: approvalsState, total: approvalsState.length, next_cursor: null, source: "mock" } as T;
  }

  if (method === "GET" && pathname === "/agent/runs") {
    return { items: MOCK_AGENT_RUNS, total: MOCK_AGENT_RUNS.length, next_cursor: null, source: "mock" } as T;
  }

  if (method === "GET" && pathname === "/platform/status") {
    return platformState as T;
  }

  if (method === "GET" && pathname === "/alerts") {
    return { items: MOCK_ALERTS, total: MOCK_ALERTS.length, next_cursor: null, source: "mock" } as T;
  }

  if (method === "GET" && pathname === "/scenarios") {
    return { items: MOCK_SCENARIOS, total: MOCK_SCENARIOS.length, next_cursor: null, source: "mock" } as T;
  }

  // Interactive mock mutations demonstrating contract behaviors (409 conflicts, idempotency replay, kill switch)
  if (method === "POST" && pathname === "/controls/kill-switch") {
    const body = (options.body ?? {}) as { engaged?: boolean };
    const engaged = Boolean(body.engaged);
    platformState = {
      ...platformState,
      kill_switch_engaged: engaged,
      autonomy: engaged ? "L0" : "L2",
      updated_at: new Date().toISOString(),
    };
    return platformState as T;
  }

  if (method === "POST" && pathname === "/controls/autonomy") {
    const body = (options.body ?? {}) as { autonomy?: AutonomyLevel };
    if (platformState.kill_switch_engaged && body.autonomy !== "L0") {
      throw new ApiError(409, {
        error: "KILL_SWITCH_ACTIVE",
        message: "Cannot raise autonomy while kill switch is engaged.",
        detail: "Disengage the kill switch before changing autonomy.",
      });
    }
    platformState = {
      ...platformState,
      autonomy: body.autonomy ?? platformState.autonomy,
      updated_at: new Date().toISOString(),
    };
    return platformState as T;
  }

  if (method === "POST" && pathname.endsWith("/approvals")) {
    const incidentId = pathname.split("/")[2];
    const body = (options.body ?? {}) as {
      approval_id?: string;
      decision?: "approved" | "rejected";
      rationale?: string;
    };
    const target = approvalsState.find((a) => a.id === body.approval_id);
    if (!target) {
      throw new ApiError(404, { error: "APPROVAL_NOT_FOUND", message: "Approval not found.", detail: "" });
    }
    if (target.status === "blocked") {
      throw new ApiError(409, {
        error: "POLICY_BLOCKED_CONFLICT",
        message: "Blocked controller conflict cannot be approved.",
        detail: target.block_reason || "Use the GitOps PR workflow instead.",
      });
    }
    const decision = body.decision ?? "approved";
    approvalsState = approvalsState.map((a) =>
      a.id === target.id ? { ...a, status: decision } : a
    );
    incidentsState = incidentsState.map((inc) =>
      inc.id === incidentId
        ? {
            ...inc,
            status: decision === "approved" ? "EXECUTING" : "NEEDS_REVIEW",
            review_status: decision === "approved" ? "HUMAN_CONFIRMED" : "HUMAN_DECLINED",
            version: inc.version + 1,
          }
        : inc
    );
    historyState = [
      {
        id: `EVT-${Date.now()}`,
        entity_id: incidentId,
        event_type: `approval_${decision}`,
        actor: "operator-mock",
        timestamp: new Date().toISOString(),
        summary: `Approval ${target.id} ${decision}: ${body.rationale || "No rationale provided"}`,
        evidence_ids: [target.plan_id],
      },
      ...historyState,
    ];
    return { status: decision, approval_id: target.id } as T;
  }

  if (method === "POST" && pathname.endsWith("/actions")) {
    const incidentId = pathname.split("/")[2];
    const body = (options.body ?? {}) as { idempotency_key?: string; action_id?: string };
    const key = body.idempotency_key || "default-key";
    if (executedIdempotencyKeys.has(key)) {
      return { replayed: true, result: executedIdempotencyKeys.get(key) } as T;
    }
    const result = { action_id: body.action_id || "ACT-MOCK", status: "applied" };
    executedIdempotencyKeys.set(key, result);
    incidentsState = incidentsState.map((inc) =>
      inc.id === incidentId ? { ...inc, status: "VERIFYING", version: inc.version + 1 } : inc
    );
    return { replayed: false, result } as T;
  }

  if (method === "POST" && pathname.endsWith("/attribution")) {
    const incidentId = pathname.split("/")[2];
    const body = (options.body ?? {}) as { decision?: string; actor?: string };
    const nextStatus = body.decision === "decline" ? "NEEDS_REVIEW" : "ATTRIBUTED";
    const nextReview = body.decision === "decline" ? "HUMAN_DECLINED" : "HUMAN_CONFIRMED";
    incidentsState = incidentsState.map((inc) =>
      inc.id === incidentId
        ? { ...inc, status: nextStatus, review_status: nextReview, version: inc.version + 1 }
        : inc
    );
    return { status: nextStatus, review_status: nextReview } as T;
  }

  if (method === "POST" && pathname.endsWith("/plans")) {
    const incidentId = pathname.split("/")[2];
    incidentsState = incidentsState.map((inc) =>
      inc.id === incidentId
        ? { ...inc, status: "AWAITING_APPROVAL", version: inc.version + 1 }
        : inc
    );
    return { plan_id: `PLAN-MOCK`, incident_status: "AWAITING_APPROVAL" } as T;
  }

  if (method === "POST" && pathname.endsWith("/verification")) {
    const incidentId = pathname.split("/")[2];
    const body = (options.body ?? {}) as { recovered?: boolean };
    const nextStatus = body.recovered ? "VERIFYING" : "PLANNING";
    incidentsState = incidentsState.map((inc) =>
      inc.id === incidentId
        ? {
            ...inc,
            status: nextStatus,
            verification: body.recovered
              ? {
                  cause_removed: true,
                  symptom_resolved: true,
                  hold_seconds_remaining: 0,
                  summary: "Mock verification recorded.",
                }
              : inc.verification,
            version: inc.version + 1,
          }
        : inc
    );
    return { recovered: Boolean(body.recovered), incident_status: nextStatus } as T;
  }

  if (method === "POST" && pathname.endsWith("/closure")) {
    const incidentId = pathname.split("/")[2];
    const target = incidentsState.find((i) => i.id === incidentId);
    if (!target?.verification?.symptom_resolved) {
      throw new ApiError(409, {
        error: "VERIFICATION_FAILED",
        message: "A verification must be recorded before closure.",
        detail: "Run Verify Recovery first.",
      });
    }
    incidentsState = incidentsState.map((inc) =>
      inc.id === incidentId ? { ...inc, status: "RESOLVED", version: inc.version + 1 } : inc
    );
    return { status: "RESOLVED", error_budget_consumed: target.error_budget_consumed } as T;
  }

  throw new ApiError(404, {
    error: "MOCK_ROUTE_NOT_FOUND",
    message: `No mock handler for ${method} ${pathname}`,
    detail: "Implement this route in src/lib/mock-adapter.ts or connect the live backend.",
  });
}
