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
  return { pathname: url.pathname, searchParams: url.searchParams };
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
    const body = (options.body ?? {}) as { idempotency_key?: string; action_id?: string };
    const key = body.idempotency_key || "default-key";
    if (executedIdempotencyKeys.has(key)) {
      return { ...(executedIdempotencyKeys.get(key) as object), replayed: true } as T;
    }
    const result = { action_id: body.action_id || "ACT-MOCK", status: "executed", replayed: false };
    executedIdempotencyKeys.set(key, result);
    return result as T;
  }

  throw new ApiError(404, {
    error: "MOCK_ROUTE_NOT_FOUND",
    message: `No mock handler for ${method} ${pathname}`,
    detail: "Implement this route in src/lib/mock-adapter.ts or connect the live backend.",
  });
}
