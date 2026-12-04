import { apiFetch, apiFetchEnvelope, isMockModeEnabled } from "@/lib/api";
import type {
  AgentRunDto,
  AlertDto,
  ApprovalDto,
  BackendHistoryRow,
  BackendIncidentDetail,
  BackendIncidentSummary,
  BackendObservationRow,
  BackendRevisionRow,
  BackendServicesPayload,
  BackendSloPayload,
  HistoryEventDto,
  IncidentDetailDto,
  IncidentStageResult,
  IncidentStatus,
  IncidentSummaryDto,
  ObservationDto,
  PaginatedResponse,
  PlatformStatusDto,
  RevisionDto,
  ScenarioDto,
  ServiceDto,
  SloServiceDto,
  SloWindowDto,
  TopologyDto,
  TopologyEdgeDto,
  TopologyNodeDto,
} from "@/types/api";

function deriveStagesFromStatus(status: IncidentStatus): IncidentStageResult[] {
  const order: IncidentStageResult["stage"][] = [
    "Collect",
    "Observe",
    "Correlate",
    "Attribute",
    "Decide",
    "Remediate",
    "Verify",
    "Learn",
  ];

  const activeIndexMap: Record<IncidentStatus, number> = {
    DETECTED: 1,
    ATTRIBUTING: 3,
    ATTRIBUTED: 4,
    NEEDS_REVIEW: 3,
    PLANNING: 4,
    AWAITING_APPROVAL: 4,
    EXECUTING: 5,
    VERIFYING: 6,
    RESOLVED: 8,
    ESCALATED: 4,
  };

  const activeIdx = activeIndexMap[status] ?? 0;

  return order.map((stage, idx) => {
    if (idx < activeIdx) return { stage, status: "done" };
    if (idx === activeIdx) {
      if (status === "AWAITING_APPROVAL" || status === "NEEDS_REVIEW") {
        return { stage, status: "held", note: `Status: ${status}` };
      }
      if (status === "ESCALATED") {
        return { stage, status: "failed", note: "Escalated to human operator" };
      }
      return { stage, status: "active" };
    }
    return { stage, status: "pending" };
  });
}

function derivePermittedCommands(status: IncidentStatus): string[] {
  switch (status) {
    case "DETECTED":
    case "ATTRIBUTING":
    case "NEEDS_REVIEW":
      return ["confirm_attribution", "decline_attribution"];
    case "ATTRIBUTED":
    case "PLANNING":
      return ["create_plan", "decline_attribution"];
    case "AWAITING_APPROVAL":
      return ["approve_plan", "reject_plan", "execute_action"];
    case "EXECUTING":
      return ["execute_action"];
    case "VERIFYING":
      return ["verify_recovery", "close_incident"];
    default:
      return [];
  }
}

export async function fetchServices(
  signal?: AbortSignal
): Promise<PaginatedResponse<ServiceDto>> {
  if (isMockModeEnabled()) {
    return apiFetch<PaginatedResponse<ServiceDto>>("/api/v1/services", { signal });
  }

  const raw = await apiFetch<BackendServicesPayload>("/api/v1/services", { signal });
  const edgeService = raw.edge_service;
  const edgePath = raw.edge_path_services ?? [];
  const offPath = raw.off_path_services ?? [];

  const items: ServiceDto[] = [
    ...edgePath.map((name) => ({
      id: name,
      name,
      owner: "—",
      tier: (name === edgeService ? "edge" : "core") as "edge" | "core",
      edge_member: true,
      replicas_ready: null,
      replicas_desired: null,
      request_rate_rps: null,
      user_visible_error_rate: null,
      internal_error_rate: null,
      burn_1h: null,
      burn_6h: null,
      excluded_count: null,
      readiness: "unknown" as const,
    })),
    ...offPath.map((name) => ({
      id: name,
      name,
      owner: "—",
      tier: "off-edge" as const,
      edge_member: false,
      replicas_ready: null,
      replicas_desired: null,
      request_rate_rps: null,
      user_visible_error_rate: null,
      internal_error_rate: null,
      burn_1h: null,
      burn_6h: null,
      excluded_count: null,
      readiness: "unknown" as const,
    })),
  ];

  return { items, total: items.length, next_cursor: null, source: "live" };
}

export async function fetchSlo(
  signal?: AbortSignal
): Promise<PaginatedResponse<SloServiceDto>> {
  if (isMockModeEnabled()) {
    return apiFetch<PaginatedResponse<SloServiceDto>>("/api/v1/slo", { signal });
  }

  const raw = await apiFetch<BackendSloPayload>("/api/v1/slo", { signal });
  const slo = raw.slo ?? {};
  const serviceId = typeof slo.edge_service === "string" ? slo.edge_service : "gateway-edge";
  const objective = typeof slo.objective === "number" ? slo.objective : 0.999;

  const rawWindows = Array.isArray(slo.windows) ? slo.windows : [];
  const windows: SloWindowDto[] = rawWindows.map((w, idx) => ({
    window: String(w.name ?? w.window ?? `window-${idx + 1}`),
    burn_rate: typeof w.burn_rate === "number" ? w.burn_rate : null,
    threshold:
      typeof w.burn_threshold === "number"
        ? w.burn_threshold
        : typeof w.threshold === "number"
          ? w.threshold
          : Number(slo.page_threshold ?? 14.4),
    sufficient_data: Boolean(w.burn_rate !== undefined),
    note: w.long && w.short ? `${String(w.long)}/${String(w.short)}` : undefined,
  }));

  const item: SloServiceDto = {
    service_id: serviceId,
    objective,
    remaining_budget_pct: null,
    raw_sli: null,
    corrected_sli: null,
    numerator_good: null,
    denominator_total: null,
    exclusions: [],
    windows,
  };

  return { items: [item], total: 1, next_cursor: null, source: "live" };
}

export async function fetchObservations(
  filters?: { kind?: string; service?: string; limit?: number },
  signal?: AbortSignal
): Promise<PaginatedResponse<ObservationDto>> {
  const limit = filters?.limit ?? 20;
  if (isMockModeEnabled()) {
    const qs = new URLSearchParams({ limit: String(limit) });
    if (filters?.kind) qs.set("kind", filters.kind);
    if (filters?.service) qs.set("service", filters.service);
    return apiFetch<PaginatedResponse<ObservationDto>>(
      `/api/v1/observations?${qs.toString()}`,
      { signal }
    );
  }

  const qs = new URLSearchParams({ limit: String(limit) });
  if (filters?.service) qs.set("service", filters.service);

  const { data, meta } = await apiFetchEnvelope<BackendObservationRow[]>(
    `/api/v1/observations?${qs.toString()}`,
    { signal }
  );

  const mapped: ObservationDto[] = (data ?? [])
    .filter((row) => !filters?.kind || row.kind === filters.kind)
    .map((row) => {
      const payload = row.payload ?? {};
      let summary = `${row.kind} observation on ${row.service}`;
      let queryText = `service=${row.service}`;
      const flatAttrs: Record<string, string | number | boolean> = {};
      let traceId: string | undefined;

      if (row.kind === "metric") {
        const name = String(payload.name ?? "metric");
        const val = payload.value ?? "—";
        summary = `${name} = ${String(val)}`;
        const labels =
          payload.labels && typeof payload.labels === "object"
            ? (payload.labels as Record<string, unknown>)
            : {};
        queryText = `${name}${JSON.stringify(labels)}`;
        flatAttrs.value = typeof val === "number" || typeof val === "string" ? val : String(val);
        for (const [k, v] of Object.entries(labels)) {
          if (typeof v === "string" || typeof v === "number" || typeof v === "boolean") {
            flatAttrs[k] = v;
          }
        }
      } else if (row.kind === "log") {
        summary = String(payload.message ?? summary);
        traceId = typeof payload.trace_id === "string" ? payload.trace_id : undefined;
        queryText = `service="${row.service}" level="${String(payload.level ?? "info")}"`;
        for (const [k, v] of Object.entries(payload)) {
          if (k !== "message" && (typeof v === "string" || typeof v === "number" || typeof v === "boolean")) {
            flatAttrs[k] = v;
          }
        }
      } else if (row.kind === "span") {
        traceId = typeof payload.trace_id === "string" ? payload.trace_id : undefined;
        const spanId = String(payload.span_id ?? "unknown");
        const statusCode = payload.status_code ?? "OK";
        summary = `Span ${spanId} on ${row.service} (status ${String(statusCode)})`;
        queryText = `trace_id="${traceId ?? ""}" span_id="${spanId}"`;
        flatAttrs.status_code =
          typeof statusCode === "string" || typeof statusCode === "number"
            ? statusCode
            : String(statusCode);
        const attrs =
          payload.attributes && typeof payload.attributes === "object"
            ? (payload.attributes as Record<string, unknown>)
            : {};
        for (const [k, v] of Object.entries(attrs)) {
          if (typeof v === "string" || typeof v === "number" || typeof v === "boolean") {
            flatAttrs[k] = v;
          }
        }
      }

      return {
        id: row.id,
        kind: row.kind,
        service: row.service,
        timestamp: row.timestamp,
        summary,
        query_text: queryText,
        attributes: flatAttrs,
        trace_id: traceId,
      };
    });

  return {
    items: mapped,
    total: mapped.length,
    next_cursor: meta?.pagination?.next_cursor ?? null,
    source: "live",
    pagination: meta?.pagination ?? null,
  };
}

export async function fetchRevisions(
  filters?: { source?: string; object_name?: string; limit?: number },
  signal?: AbortSignal
): Promise<PaginatedResponse<RevisionDto>> {
  const limit = filters?.limit ?? 20;
  if (isMockModeEnabled()) {
    const qs = new URLSearchParams({ limit: String(limit) });
    if (filters?.source) qs.set("source", filters.source);
    if (filters?.object_name) qs.set("object_name", filters.object_name);
    return apiFetch<PaginatedResponse<RevisionDto>>(
      `/api/v1/revisions?${qs.toString()}`,
      { signal }
    );
  }

  const qs = new URLSearchParams({ limit: String(limit) });
  if (filters?.object_name) qs.set("object_name", filters.object_name);

  const { data, meta } = await apiFetchEnvelope<BackendRevisionRow[]>(
    `/api/v1/revisions?${qs.toString()}`,
    { signal }
  );

  const items: RevisionDto[] = (data ?? [])
    .map((r) => ({
      id: r.id,
      source: "git" as const,
      repository: r.repository,
      path: r.path,
      object_kind: r.object_kind,
      object_name: r.object_name,
      author: r.author,
      merged_by: null,
      committed_at: r.committed_at,
      merged_at: null,
      synced_at: null,
      is_emergency: r.is_emergency,
      change_record: r.commit_sha,
      message: r.message,
      diff_before: `${r.field}: ${r.previous_value}`,
      diff_after: `${r.field}: ${r.current_value}`,
    }))
    .filter((rev) => !filters?.source || rev.source === filters.source);

  return {
    items,
    total: items.length,
    next_cursor: meta?.pagination?.next_cursor ?? null,
    source: "live",
    pagination: meta?.pagination ?? null,
  };
}

const KNOWN_SERVICES = [
  "gateway-edge",
  "payments-api",
  "ledger-service",
  "kyc-service",
  "fx-rates-service",
  "fx-rates-cache",
  "settlement-service",
  "notification-service",
];

function inferServiceFromSummary(summary: string): string {
  const lower = summary.toLowerCase();
  return KNOWN_SERVICES.find((svc) => lower.includes(svc)) ?? "—";
}

export async function fetchIncidents(
  filters?: {
    severity?: string;
    status?: string;
    service?: string;
    page?: number;
    page_size?: number;
  },
  signal?: AbortSignal
): Promise<PaginatedResponse<IncidentSummaryDto>> {
  const page = filters?.page ?? 1;
  const pageSize = filters?.page_size ?? 20;

  if (isMockModeEnabled()) {
    const qs = new URLSearchParams({
      page: String(page),
      page_size: String(pageSize),
    });
    if (filters?.severity) qs.set("severity", filters.severity);
    if (filters?.status) qs.set("status", filters.status);
    if (filters?.service) qs.set("service", filters.service);
    return apiFetch<PaginatedResponse<IncidentSummaryDto>>(
      `/api/v1/incidents?${qs.toString()}`,
      { signal }
    );
  }

  const { data, meta } = await apiFetchEnvelope<BackendIncidentSummary[]>(
    `/api/v1/incidents?page=${page}&page_size=${pageSize}`,
    { signal }
  );

  const mapped: IncidentSummaryDto[] = (data ?? [])
    .map((inc) => ({
      id: inc.id,
      scenario_id: null,
      summary: inc.summary,
      severity: inc.severity,
      severity_reason: "",
      status: inc.status,
      review_status:
        inc.status === "NEEDS_REVIEW" || inc.status === "AWAITING_APPROVAL"
          ? ("PENDING_REVIEW" as const)
          : ("NONE" as const),
      version: 1,
      primary_service: inferServiceFromSummary(inc.summary),
      affected_route: "—",
      cause_vs_symptom: inc.summary,
      owner: "—",
      alert_count: null,
      error_budget_consumed: inc.error_budget_consumed,
      source: "live" as const,
      detected_at: null,
      updated_at: null,
    }))
    .filter(
      (inc) =>
        (!filters?.severity || inc.severity === filters.severity) &&
        (!filters?.status || inc.status === filters.status) &&
        (!filters?.service || inc.primary_service === filters.service)
    );

  return {
    items: mapped,
    total: meta?.pagination?.total_items ?? mapped.length,
    next_cursor: null,
    source: "live",
    pagination: meta?.pagination ?? null,
  };
}

export async function fetchIncidentDetail(
  id: string,
  signal?: AbortSignal
): Promise<IncidentDetailDto> {
  if (isMockModeEnabled()) {
    return apiFetch<IncidentDetailDto>(`/api/v1/incidents/${encodeURIComponent(id)}`, {
      signal,
    });
  }

  const inc = await apiFetch<BackendIncidentDetail>(
    `/api/v1/incidents/${encodeURIComponent(id)}`,
    { signal }
  );

  const cause = inc.attributed_cause;
  const candidate = cause
    ? [
        {
          id: "CAND-LIVE-01",
          target_id: `${cause.object_kind ?? "Resource"}/${cause.object_name ?? "unknown"}`,
          object_kind: cause.object_kind ?? "Resource",
          object_name: cause.object_name ?? "unknown",
          field: cause.field ?? null,
          previous_value: cause.previous_value ?? null,
          current_value: cause.current_value ?? null,
          change_id: cause.change_event ?? null,
          mechanism: cause.failure_mode
            ? `Failure mode: ${cause.failure_mode}`
            : "Attributed from stored telemetry & config revisions.",
          confidence_band: "high" as const,
          support_ids: cause.change_event ? [cause.change_event] : [],
          contradict_ids: [],
          ruled_out: Array.isArray(cause.ruled_out) ? cause.ruled_out : [],
          summary: `${cause.object_kind ?? "Object"}/${cause.object_name ?? "unknown"} (${cause.previous_value ?? "?"} -> ${cause.current_value ?? "?"})`,
        },
      ]
    : [];

  return {
    id: inc.id,
    scenario_id: null,
    run_id: inc.id,
    summary: inc.summary,
    severity: inc.severity,
    severity_reason: inc.severity_reason,
    status: inc.status,
    review_status:
      inc.status === "NEEDS_REVIEW" || inc.status === "AWAITING_APPROVAL"
        ? "PENDING_REVIEW"
        : "NONE",
    version: 1,
    autonomy: "L2",
    primary_service: cause?.object_name ?? inc.blast_radius[0] ?? "unknown",
    affected_route: "—",
    cause_vs_symptom: inc.summary,
    owner: "—",
    alert_count: null,
    error_budget_consumed: inc.error_budget_consumed,
    error_budget_remaining: inc.error_budget_remaining,
    blast_radius: inc.blast_radius ?? [],
    source: "live",
    detected_at: null,
    updated_at: null,
    stage_results: deriveStagesFromStatus(inc.status),
    slo: {
      raw_sli: null,
      corrected_sli: null,
      numerator_good: null,
      denominator_total: null,
      burn_1h: null,
      excluded_canary: null,
      excluded_shed: null,
    },
    impact: {
      affected_journeys: [],
      affected_routes: [],
      affected_pods: inc.blast_radius ?? [],
      edge_error_rate: null,
      internal_error_rate: null,
      retry_attempts: null,
      failed_attempts: null,
      attempts_per_failed_request: null,
      load_amplification: null,
    },
    attribution: {
      candidates: candidate,
      evidence_gaps: [],
      review_question: null,
    },
    plan: null,
    actions: [],
    verification: null,
    agent_run_id: null,
    permitted_commands: derivePermittedCommands(inc.status),
  };
}

export async function fetchHistory(
  entityId: string,
  limit = 20,
  signal?: AbortSignal
): Promise<PaginatedResponse<HistoryEventDto>> {
  if (isMockModeEnabled()) {
    return apiFetch<PaginatedResponse<HistoryEventDto>>(
      `/api/v1/history/${encodeURIComponent(entityId)}?limit=${limit}`,
      { signal }
    );
  }

  if (entityId !== "all") {
    const { data, meta } = await apiFetchEnvelope<BackendHistoryRow[]>(
      `/api/v1/history/${encodeURIComponent(entityId)}?limit=${limit}`,
      { signal }
    );
    const items: HistoryEventDto[] = (data ?? []).map((r) => ({
      id: r.id,
      entity_id: r.entity_id,
      event_type: r.event_type,
      actor: r.actor,
      timestamp: r.timestamp,
      summary: r.note,
      evidence_ids: [],
    }));
    return {
      items,
      total: items.length,
      next_cursor: meta?.pagination?.next_cursor ?? null,
      source: "live",
      pagination: meta?.pagination ?? null,
    };
  }

  const incidentsRes = await fetchIncidents({ page: 1, page_size: 20 }, signal);
  const perIncident = await Promise.all(
    incidentsRes.items.map((inc) =>
      apiFetch<BackendHistoryRow[]>(
        `/api/v1/history/${encodeURIComponent(inc.id)}?limit=${limit}`,
        { signal }
      ).catch(() => [])
    )
  );
  const items: HistoryEventDto[] = perIncident
    .flat()
    .map((r) => ({
      id: r.id,
      entity_id: r.entity_id,
      event_type: r.event_type,
      actor: r.actor,
      timestamp: r.timestamp,
      summary: r.note,
      evidence_ids: [],
    }))
    .sort((a, b) => (a.timestamp < b.timestamp ? 1 : -1))
    .slice(0, limit);

  return { items, total: items.length, next_cursor: null, source: "live" };
}

export async function fetchTopology(signal?: AbortSignal): Promise<TopologyDto> {
  if (isMockModeEnabled()) {
    return apiFetch<TopologyDto>("/api/v1/topology", { signal });
  }

  const [servicesRes, incidentsRes] = await Promise.all([
    fetchServices(signal),
    fetchIncidents(undefined, signal).catch(() => ({ items: [] as IncidentSummaryDto[] })),
  ]);

  const activeDetails = await Promise.all(
    incidentsRes.items
      .filter((i) => i.status !== "RESOLVED")
      .slice(0, 5)
      .map((i) => fetchIncidentDetail(i.id, signal).catch(() => null))
  );

  const impactedServices = new Set<string>();
  const rootCauseServices = new Set<string>();
  for (const d of activeDetails) {
    if (!d) continue;
    for (const svc of d.blast_radius) impactedServices.add(svc);
    for (const c of d.attribution.candidates) rootCauseServices.add(c.object_name);
  }

  const nodes: TopologyNodeDto[] = servicesRes.items.map((s) => ({
    id: s.id,
    label: s.name,
    tier: s.tier,
    status: rootCauseServices.has(s.id)
      ? "critical"
      : impactedServices.has(s.id)
        ? "degraded"
        : "healthy",
    rps: null,
    error_rate: null,
  }));

  const serviceIds = new Set(nodes.map((n) => n.id));
  const candidateEdges: Omit<TopologyEdgeDto, "rps">[] = [
    { id: "e-gw-pay", source: "gateway-edge", target: "payments-api", protocol: "HTTP/1.1" },
    {
      id: "e-pay-led",
      source: "payments-api",
      target: "ledger-service",
      protocol: "HTTP/1.1",
      note: rootCauseServices.has("ledger-service") ? "503 UO" : undefined,
    },
    { id: "e-pay-kyc", source: "payments-api", target: "kyc-service", protocol: "gRPC" },
    { id: "e-pay-fx", source: "payments-api", target: "fx-rates-service", protocol: "HTTP/2" },
    {
      id: "e-fx-cache",
      source: "fx-rates-service",
      target: "fx-rates-cache",
      protocol: "Cache (off-edge)",
    },
    {
      id: "e-led-settle",
      source: "ledger-service",
      target: "settlement-service",
      protocol: "Async (off-edge)",
    },
    {
      id: "e-pay-notify",
      source: "payments-api",
      target: "notification-service",
      protocol: "Async (off-edge)",
    },
  ];

  const edges: TopologyEdgeDto[] = candidateEdges
    .filter((e) => serviceIds.has(e.source) && serviceIds.has(e.target))
    .map((e) => ({ ...e, rps: null }));

  return { nodes, edges, source: "live" };
}

export async function fetchPlatformStatus(
  signal?: AbortSignal
): Promise<PlatformStatusDto> {
  if (isMockModeEnabled()) {
    return apiFetch<PlatformStatusDto>("/api/v1/platform/status", { signal });
  }

  const [ready, live] = await Promise.all([
    apiFetch<{ status: string }>("/health/ready", { signal }),
    apiFetch<{ status: string }>("/health/live", { signal }).catch(() => ({
      status: "unknown",
    })),
  ]);
  return {
    mode: "live",
    autonomy: "L2",
    kill_switch_engaged: false,
    api_instances: [
      { id: "fastapi-ready", status: ready.status === "ready" ? "ready" : "down" },
      { id: "fastapi-live", status: live.status === "ok" ? "ready" : "down" },
    ],
    worker_heartbeat_age_s: null,
    queue_depth: null,
    collector_status: "unknown",
    llm_adapter_status: "unknown",
    updated_at: new Date().toISOString(),
  };
}

export async function fetchMetricsText(signal?: AbortSignal): Promise<string> {
  if (isMockModeEnabled()) {
    return "# TYPE cha_bagan_incidents_total gauge\ncha_bagan_incidents_total 3\n";
  }
  const target =
    typeof window !== "undefined" ? "/api/backend/metrics" : "/metrics";
  const res = await fetch(target, { signal, cache: "no-store" });
  if (!res.ok) {
    throw new Error(`Failed to fetch /metrics (${res.status})`);
  }
  return res.text();
}

export async function fetchApprovals(
  signal?: AbortSignal
): Promise<PaginatedResponse<ApprovalDto>> {
  if (isMockModeEnabled()) {
    return apiFetch<PaginatedResponse<ApprovalDto>>("/api/v1/approvals", { signal });
  }
  return { items: [], total: 0, next_cursor: null, source: "live" };
}

export async function fetchAgentRuns(
  signal?: AbortSignal
): Promise<PaginatedResponse<AgentRunDto>> {
  if (isMockModeEnabled()) {
    return apiFetch<PaginatedResponse<AgentRunDto>>("/api/v1/agent/runs", { signal });
  }
  return { items: [], total: 0, next_cursor: null, source: "live" };
}

export async function fetchAlerts(
  signal?: AbortSignal
): Promise<PaginatedResponse<AlertDto>> {
  if (isMockModeEnabled()) {
    return apiFetch<PaginatedResponse<AlertDto>>("/api/v1/alerts", { signal });
  }
  return { items: [], total: 0, next_cursor: null, source: "live" };
}

export async function fetchScenarios(
  signal?: AbortSignal
): Promise<PaginatedResponse<ScenarioDto>> {
  if (isMockModeEnabled()) {
    return apiFetch<PaginatedResponse<ScenarioDto>>("/api/v1/scenarios", { signal });
  }
  return { items: [], total: 0, next_cursor: null, source: "live" };
}
