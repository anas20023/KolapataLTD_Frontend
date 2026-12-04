import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiFetch } from "@/lib/api";
import { queryKeys } from "@/lib/query-keys";
import type {
  AgentRunDto,
  AlertDto,
  ApprovalDto,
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

function buildQueryString(params: Record<string, string | undefined>): string {
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v) qs.set(k, v);
  }
  const encoded = qs.toString();
  return encoded ? `?${encoded}` : "";
}

export function useServicesQuery() {
  return useQuery({
    queryKey: queryKeys.services,
    queryFn: ({ signal }) =>
      apiFetch<PaginatedResponse<ServiceDto>>("/services", { signal }),
  });
}

export function useSloQuery(serviceId?: string) {
  return useQuery({
    queryKey: queryKeys.slo(serviceId),
    queryFn: ({ signal }) =>
      apiFetch<PaginatedResponse<SloServiceDto>>("/slo", { signal }),
  });
}

export function useIncidentsQuery(filters?: {
  severity?: string;
  status?: string;
  service?: string;
}) {
  return useQuery({
    queryKey: queryKeys.incidents(filters),
    queryFn: ({ signal }) =>
      apiFetch<PaginatedResponse<IncidentSummaryDto>>(
        `/incidents${buildQueryString({
          severity: filters?.severity,
          status: filters?.status,
          service: filters?.service,
        })}`,
        { signal }
      ),
  });
}

export function useIncidentDetailQuery(id: string) {
  return useQuery({
    queryKey: queryKeys.incidentDetail(id),
    queryFn: ({ signal }) =>
      apiFetch<IncidentDetailDto>(`/incidents/${encodeURIComponent(id)}`, { signal }),
    enabled: Boolean(id),
  });
}

export function useObservationsQuery(filters?: { kind?: string; service?: string }) {
  return useQuery({
    queryKey: queryKeys.observations(filters),
    queryFn: ({ signal }) =>
      apiFetch<PaginatedResponse<ObservationDto>>(
        `/observations${buildQueryString({
          kind: filters?.kind,
          service: filters?.service,
        })}`,
        { signal }
      ),
  });
}

export function useRevisionsQuery(source?: string) {
  return useQuery({
    queryKey: queryKeys.revisions(source),
    queryFn: ({ signal }) =>
      apiFetch<PaginatedResponse<RevisionDto>>(
        `/revisions${buildQueryString({ source })}`,
        { signal }
      ),
  });
}

export function useTopologyQuery() {
  return useQuery({
    queryKey: queryKeys.topology,
    queryFn: ({ signal }) => apiFetch<TopologyDto>("/topology", { signal }),
  });
}

export function useApprovalsQuery() {
  return useQuery({
    queryKey: queryKeys.approvals,
    queryFn: ({ signal }) =>
      apiFetch<PaginatedResponse<ApprovalDto>>("/approvals", { signal }),
  });
}

export function useAgentRunsQuery() {
  return useQuery({
    queryKey: queryKeys.agentRuns,
    queryFn: ({ signal }) =>
      apiFetch<PaginatedResponse<AgentRunDto>>("/agent/runs", { signal }),
  });
}

export function useHistoryQuery(entityId = "all") {
  return useQuery({
    queryKey: queryKeys.history(entityId),
    queryFn: ({ signal }) =>
      apiFetch<PaginatedResponse<HistoryEventDto>>(
        `/history/${encodeURIComponent(entityId)}`,
        { signal }
      ),
  });
}

export function usePlatformStatusQuery() {
  return useQuery({
    queryKey: queryKeys.platformStatus,
    queryFn: ({ signal }) => apiFetch<PlatformStatusDto>("/platform/status", { signal }),
  });
}

export function useAlertsQuery() {
  return useQuery({
    queryKey: queryKeys.alerts,
    queryFn: ({ signal }) =>
      apiFetch<PaginatedResponse<AlertDto>>("/alerts", { signal }),
  });
}

export function useScenariosQuery() {
  return useQuery({
    queryKey: queryKeys.scenarios,
    queryFn: ({ signal }) =>
      apiFetch<PaginatedResponse<ScenarioDto>>("/scenarios", { signal }),
  });
}

export function useKillSwitchMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (engaged: boolean) =>
      apiFetch<PlatformStatusDto>("/controls/kill-switch", {
        method: "POST",
        body: { engaged },
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.platformStatus });
    },
  });
}

export function useApprovalDecisionMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: {
      incidentId: string;
      approvalId: string;
      decision: "approved" | "rejected";
      rationale: string;
    }) =>
      apiFetch<{ status: string; approval_id: string }>(
        `/incidents/${encodeURIComponent(input.incidentId)}/approvals`,
        {
          method: "POST",
          body: {
            approval_id: input.approvalId,
            decision: input.decision,
            rationale: input.rationale,
          },
        }
      ),
    onSuccess: (_data, vars) => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.approvals });
      void queryClient.invalidateQueries({ queryKey: queryKeys.incidents() });
      void queryClient.invalidateQueries({
        queryKey: queryKeys.incidentDetail(vars.incidentId),
      });
      void queryClient.invalidateQueries({ queryKey: queryKeys.history("all") });
    },
  });
}
