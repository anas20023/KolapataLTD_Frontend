import { apiFetch, apiFetchEnvelope, isMockModeEnabled } from "@/lib/api";
import type {
  AgentRunDetailDto,
  AgentRunDto,
  AlertDto,
  ApprovalDto,
  AutonomousFeedItemDto,
  AutonomousStatusDto,
  HistoryEventDto,
  IncidentDetailDto,
  IncidentSummaryDto,
  ObservationDto,
  PaginatedResponse,
  PlatformStatusDto,
  RevisionDto,
  ScenarioDto,
  ServiceDto,
  SloServiceDto,
  TopologyDto,
} from "@/types/api";

async function fetchPaginatedList<T>(
  path: string,
  signal?: AbortSignal
): Promise<PaginatedResponse<T>> {
  const { data, meta } = await apiFetchEnvelope<T[] | PaginatedResponse<T>>(
    path,
    { signal }
  );

  if (!Array.isArray(data)) {
    return data;
  }

  return {
    items: data,
    total: meta?.pagination?.total_items ?? data.length,
    next_cursor: meta?.pagination?.next_cursor ?? null,
    source: isMockModeEnabled() ? "mock" : "live",
    pagination: meta?.pagination ?? null,
  };
}

export async function fetchServices(
  signal?: AbortSignal
): Promise<PaginatedResponse<ServiceDto>> {
  return fetchPaginatedList<ServiceDto>("/api/v1/services", signal);
}

export async function fetchSlo(
  signal?: AbortSignal
): Promise<PaginatedResponse<SloServiceDto>> {
  return fetchPaginatedList<SloServiceDto>("/api/v1/slo", signal);
}

export async function fetchObservations(
  filters?: { kind?: string; service?: string; limit?: number },
  signal?: AbortSignal
): Promise<PaginatedResponse<ObservationDto>> {
  const limit = filters?.limit ?? 20;
  const qs = new URLSearchParams({ limit: String(limit) });
  if (filters?.kind) qs.set("kind", filters.kind);
  if (filters?.service) qs.set("service", filters.service);
  return fetchPaginatedList<ObservationDto>(
    `/api/v1/observations?${qs.toString()}`,
    signal
  );
}

export async function fetchRevisions(
  filters?: { source?: string; object_name?: string; limit?: number },
  signal?: AbortSignal
): Promise<PaginatedResponse<RevisionDto>> {
  const limit = filters?.limit ?? 20;
  const qs = new URLSearchParams({ limit: String(limit) });
  if (filters?.source) qs.set("source", filters.source);
  if (filters?.object_name) qs.set("object_name", filters.object_name);
  return fetchPaginatedList<RevisionDto>(
    `/api/v1/revisions?${qs.toString()}`,
    signal
  );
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
  const qs = new URLSearchParams({
    page: String(page),
    page_size: String(pageSize),
  });
  if (filters?.severity) qs.set("severity", filters.severity);
  if (filters?.status) qs.set("status", filters.status);
  if (filters?.service) qs.set("service", filters.service);
  return fetchPaginatedList<IncidentSummaryDto>(
    `/api/v1/incidents?${qs.toString()}`,
    signal
  );
}

export async function fetchIncidentDetail(
  id: string,
  signal?: AbortSignal
): Promise<IncidentDetailDto> {
  return apiFetch<IncidentDetailDto>(
    `/api/v1/incidents/${encodeURIComponent(id)}`,
    { signal }
  );
}

export async function fetchHistory(
  entityId: string,
  limit = 20,
  signal?: AbortSignal
): Promise<PaginatedResponse<HistoryEventDto>> {
  return fetchPaginatedList<HistoryEventDto>(
    `/api/v1/history/${encodeURIComponent(entityId)}?limit=${limit}`,
    signal
  );
}

export async function fetchTopology(signal?: AbortSignal): Promise<TopologyDto> {
  return apiFetch<TopologyDto>("/api/v1/topology", { signal });
}

export async function fetchPlatformStatus(
  signal?: AbortSignal
): Promise<PlatformStatusDto> {
  return apiFetch<PlatformStatusDto>("/api/v1/platform/status", { signal });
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
  return fetchPaginatedList<ApprovalDto>("/api/v1/approvals", signal);
}

export async function fetchAgentRuns(
  signal?: AbortSignal
): Promise<PaginatedResponse<AgentRunDto>> {
  return fetchPaginatedList<AgentRunDto>("/api/v1/agent/runs", signal);
}

export async function fetchAgentRunDetail(
  agentRunId: string,
  signal?: AbortSignal
): Promise<AgentRunDetailDto> {
  return apiFetch<AgentRunDetailDto>(
    `/api/v1/agent/runs/${encodeURIComponent(agentRunId)}`,
    { signal }
  );
}

export async function fetchAlerts(
  signal?: AbortSignal
): Promise<PaginatedResponse<AlertDto>> {
  return fetchPaginatedList<AlertDto>("/api/v1/alerts", signal);
}

export async function fetchScenarios(
  signal?: AbortSignal
): Promise<PaginatedResponse<ScenarioDto>> {
  return fetchPaginatedList<ScenarioDto>("/api/v1/scenarios", signal);
}

export async function fetchAutonomousStatus(
  signal?: AbortSignal
): Promise<AutonomousStatusDto> {
  return apiFetch<AutonomousStatusDto>("/api/v1/autonomous/status", { signal });
}

export async function fetchAutonomousFeed(
  limit = 15,
  signal?: AbortSignal
): Promise<PaginatedResponse<AutonomousFeedItemDto>> {
  return fetchPaginatedList<AutonomousFeedItemDto>(
    `/api/v1/autonomous/feed?limit=${limit}`,
    signal
  );
}
