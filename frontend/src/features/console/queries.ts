import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiFetch, createIdempotencyKey } from "@/lib/api";
import {
  fetchAgentRunDetail,
  fetchAgentRuns,
  fetchAlerts,
  fetchApprovals,
  fetchAutonomousFeed,
  fetchAutonomousStatus,
  fetchHistory,
  fetchIncidentDetail,
  fetchIncidents,
  fetchMetricsText,
  fetchObservations,
  fetchPlatformStatus,
  fetchRevisions,
  fetchScenarios,
  fetchServices,
  fetchSlo,
  fetchTopology,
} from "@/lib/backend-adapter";
import { queryKeys } from "@/lib/query-keys";
import type {
  AgentRunDto,
  AutonomousStatusDto,
  AutonomousTickResponseDto,
  AutonomyLevel,
  PlatformStatusDto,
  ScenarioRunResponseDto,
  Severity,
} from "@/types/api";

export function useServicesQuery() {
  return useQuery({
    queryKey: queryKeys.services,
    queryFn: ({ signal }) => fetchServices(signal),
  });
}

export function useSloQuery(serviceId?: string) {
  return useQuery({
    queryKey: queryKeys.slo(serviceId),
    queryFn: ({ signal }) => fetchSlo(signal),
  });
}

export function useIncidentsQuery(filters?: {
  severity?: string;
  status?: string;
  service?: string;
  page?: number;
  page_size?: number;
}) {
  return useQuery({
    queryKey: queryKeys.incidents(filters),
    queryFn: ({ signal }) => fetchIncidents(filters, signal),
  });
}

export function useIncidentDetailQuery(id: string) {
  return useQuery({
    queryKey: queryKeys.incidentDetail(id),
    queryFn: ({ signal }) => fetchIncidentDetail(id, signal),
    enabled: Boolean(id),
  });
}

export function useObservationsQuery(filters?: {
  kind?: string;
  service?: string;
  limit?: number;
}) {
  return useQuery({
    queryKey: queryKeys.observations(filters),
    queryFn: ({ signal }) => fetchObservations(filters, signal),
  });
}

export function useRevisionsQuery(filters?: {
  source?: string;
  object_name?: string;
  limit?: number;
}) {
  return useQuery({
    queryKey: queryKeys.revisions(filters),
    queryFn: ({ signal }) => fetchRevisions(filters, signal),
  });
}

export function useTopologyQuery() {
  return useQuery({
    queryKey: queryKeys.topology,
    queryFn: ({ signal }) => fetchTopology(signal),
  });
}

export function useApprovalsQuery() {
  return useQuery({
    queryKey: queryKeys.approvals,
    queryFn: ({ signal }) => fetchApprovals(signal),
  });
}

export function useAgentRunsQuery() {
  return useQuery({
    queryKey: queryKeys.agentRuns,
    queryFn: ({ signal }) => fetchAgentRuns(signal),
  });
}

export function useAgentRunDetailQuery(agentRunId: string | null) {
  return useQuery({
    queryKey: queryKeys.agentRunDetail(agentRunId ?? ""),
    queryFn: ({ signal }) => fetchAgentRunDetail(agentRunId!, signal),
    enabled: Boolean(agentRunId),
  });
}

export function useStartAgentRunMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: { incident_id: string; adapter?: "llm" | "rules" | "fault" }) =>
      apiFetch<AgentRunDto>("/api/v1/agent/runs", {
        method: "POST",
        body: {
          incident_id: body.incident_id,
          adapter: body.adapter ?? "llm",
        },
      }),
    onSuccess: (run) => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.agentRuns });
      void queryClient.invalidateQueries({ queryKey: queryKeys.incidents() });
      void queryClient.invalidateQueries({ queryKey: queryKeys.incidentDetail(run.incident_id) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.history("all") });
    },
  });
}

export function useTakeoverAgentRunMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: { agentRunId: string; actor: string; note?: string }) =>
      apiFetch<AgentRunDto>(
        `/api/v1/agent/runs/${encodeURIComponent(input.agentRunId)}/takeover`,
        {
          method: "POST",
          body: { actor: input.actor, note: input.note ?? "Human operator takeover" },
        }
      ),
    onSuccess: (run) => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.agentRuns });
      void queryClient.invalidateQueries({ queryKey: queryKeys.agentRunDetail(run.id) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.incidentDetail(run.incident_id) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.history("all") });
    },
  });
}

export function useRunScenarioMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: {
      scenarioId: string;
      adapter?: "llm" | "rules" | "fault";
      auto_investigate?: boolean;
    }) =>
      apiFetch<ScenarioRunResponseDto>(
        `/api/v1/scenarios/${encodeURIComponent(input.scenarioId)}/runs`,
        {
          method: "POST",
          body: {
            adapter: input.adapter ?? "llm",
            auto_investigate: input.auto_investigate ?? true,
          },
        }
      ),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.incidents() });
      void queryClient.invalidateQueries({ queryKey: queryKeys.agentRuns });
      void queryClient.invalidateQueries({ queryKey: queryKeys.alerts });
      void queryClient.invalidateQueries({ queryKey: queryKeys.history("all") });
    },
  });
}

export function useHistoryQuery(entityId = "all", limit = 20) {
  return useQuery({
    queryKey: queryKeys.history(entityId, limit),
    queryFn: ({ signal }) => fetchHistory(entityId, limit, signal),
  });
}

export function usePlatformStatusQuery() {
  return useQuery({
    queryKey: queryKeys.platformStatus,
    queryFn: ({ signal }) => fetchPlatformStatus(signal),
  });
}

export function usePlatformMetricsQuery() {
  return useQuery({
    queryKey: queryKeys.platformMetrics,
    queryFn: ({ signal }) => fetchMetricsText(signal),
  });
}

export function useAutonomousStatusQuery() {
  return useQuery({
    queryKey: queryKeys.autonomousStatus,
    queryFn: ({ signal }) => fetchAutonomousStatus(signal),
    refetchInterval: 5_000,
  });
}

export function useAutonomousFeedQuery(limit = 15) {
  return useQuery({
    queryKey: queryKeys.autonomousFeed,
    queryFn: ({ signal }) => fetchAutonomousFeed(limit, signal),
    refetchInterval: 5_000,
  });
}

export function useUpdateAutonomousConfigMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: {
      enabled?: boolean;
      mode?: "randomized" | "sequential" | "scheduled" | "manual";
      interval_seconds?: number;
    }) =>
      apiFetch<AutonomousStatusDto>("/api/v1/autonomous/config", {
        method: "POST",
        body,
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.autonomousStatus });
    },
  });
}

export function useTriggerAutonomousTickMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: {
      emit_baseline?: boolean;
      force_inject?: boolean;
      scenario_id?: string | null;
    }) =>
      apiFetch<AutonomousTickResponseDto>("/api/v1/autonomous/tick", {
        method: "POST",
        body,
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.autonomousStatus });
      void queryClient.invalidateQueries({ queryKey: queryKeys.autonomousFeed });
      void queryClient.invalidateQueries({ queryKey: queryKeys.incidents() });
      void queryClient.invalidateQueries({ queryKey: queryKeys.agentRuns });
      void queryClient.invalidateQueries({ queryKey: queryKeys.approvals });
      void queryClient.invalidateQueries({ queryKey: queryKeys.history("all") });
      void queryClient.invalidateQueries({ queryKey: queryKeys.platformStatus });
      void queryClient.invalidateQueries({ queryKey: queryKeys.services });
      void queryClient.invalidateQueries({ queryKey: queryKeys.topology });
    },
  });
}

export function useTestSmtpMutation() {
  return useMutation({
    mutationFn: () =>
      apiFetch<{ sent: boolean; status: string; reason?: string; recipients?: string[] }>(
        "/api/v1/controls/smtp/test",
        { method: "POST" }
      ),
  });
}

export function usePatchIncidentMutation(incidentId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: {
      severity?: Severity;
      severity_reason?: string;
      request_review?: boolean;
      actor: string;
    }) =>
      apiFetch(`/api/v1/incidents/${encodeURIComponent(incidentId)}`, {
        method: "PATCH",
        body,
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.incidents() });
      void queryClient.invalidateQueries({ queryKey: queryKeys.incidentDetail(incidentId) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.history(incidentId) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.history("all") });
    },
  });
}

export function useAlertsQuery() {
  return useQuery({
    queryKey: queryKeys.alerts,
    queryFn: ({ signal }) => fetchAlerts(signal),
  });
}

export function useScenariosQuery() {
  return useQuery({
    queryKey: queryKeys.scenarios,
    queryFn: ({ signal }) => fetchScenarios(signal),
  });
}

export function useKillSwitchMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (engaged: boolean) =>
      apiFetch<PlatformStatusDto>("/api/v1/controls/kill-switch", {
        method: "POST",
        body: { engaged },
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.platformStatus });
    },
  });
}

export function useAutonomyMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (autonomy: AutonomyLevel) =>
      apiFetch<PlatformStatusDto>("/api/v1/controls/autonomy", {
        method: "POST",
        body: { autonomy },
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
      planId: string;
      approvalId?: string;
      decision: "approve" | "reject" | "escalate";
      actor: string;
      rationale: string;
    }) =>
      apiFetch<Record<string, unknown>>(
        `/api/v1/incidents/${encodeURIComponent(input.incidentId)}/approvals`,
        {
          method: "POST",
          body: {
            plan_id: input.planId,
            approval_id: input.approvalId,
            decision: input.decision,
            actor: input.actor,
            rationale: input.rationale,
          },
        }
      ),
    onSuccess: (_data, vars) => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.approvals });
      void queryClient.invalidateQueries({ queryKey: queryKeys.autonomousFeed });
      void queryClient.invalidateQueries({ queryKey: queryKeys.incidents() });
      void queryClient.invalidateQueries({
        queryKey: queryKeys.incidentDetail(vars.incidentId),
      });
      void queryClient.invalidateQueries({ queryKey: queryKeys.history(vars.incidentId) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.history("all") });
    },
  });
}

export function useIncidentAttributionMutation(incidentId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: {
      decision: "confirm" | "correct" | "decline";
      object_kind?: string;
      object_name?: string;
      field?: string;
      previous_value?: string;
      current_value?: string;
      change_event?: string;
      ruled_out?: string[];
      actor: string;
      rationale?: string;
    }) =>
      apiFetch(`/api/v1/incidents/${encodeURIComponent(incidentId)}/attribution`, {
        method: "POST",
        body,
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.incidents() });
      void queryClient.invalidateQueries({ queryKey: queryKeys.incidentDetail(incidentId) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.history(incidentId) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.history("all") });
    },
  });
}

export function useIncidentPlanMutation(incidentId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: {
      ladder_level: string;
      action: string;
      target: string;
      actor: string;
    }) =>
      apiFetch(`/api/v1/incidents/${encodeURIComponent(incidentId)}/plans`, {
        method: "POST",
        body,
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.incidents() });
      void queryClient.invalidateQueries({ queryKey: queryKeys.incidentDetail(incidentId) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.history(incidentId) });
    },
  });
}

export function useExecuteActionMutation(incidentId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: {
      action: string;
      target: string;
      actor: string;
      plan_id?: string;
      dry_run?: boolean;
      idempotency_key?: string;
    }) =>
      apiFetch<{ action_id?: string; status?: string; replayed: boolean; result: Record<string, unknown> }>(
        `/api/v1/incidents/${encodeURIComponent(incidentId)}/actions`,
        {
          method: "POST",
          body: {
            ...body,
            idempotency_key:
              body.idempotency_key || createIdempotencyKey(`action:${incidentId}`),
          },
        }
      ),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.incidents() });
      void queryClient.invalidateQueries({ queryKey: queryKeys.incidentDetail(incidentId) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.approvals });
      void queryClient.invalidateQueries({ queryKey: queryKeys.history(incidentId) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.history("all") });
    },
  });
}

export function useVerificationMutation(incidentId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: { actor: string; note?: string }) =>
      apiFetch<{
        recovered?: boolean;
        cause_removed?: boolean;
        symptom_resolved?: boolean;
        hold_satisfied?: boolean;
        summary?: string;
        incident_status?: string;
      }>(`/api/v1/incidents/${encodeURIComponent(incidentId)}/verification`, {
        method: "POST",
        body,
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.incidents() });
      void queryClient.invalidateQueries({ queryKey: queryKeys.incidentDetail(incidentId) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.history(incidentId) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.history("all") });
    },
  });
}

export function useReopenIncidentMutation(incidentId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (actor: string) =>
      apiFetch(
        `/api/v1/incidents/${encodeURIComponent(incidentId)}/reopen?actor=${encodeURIComponent(actor)}`,
        { method: "POST" }
      ),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.incidents() });
      void queryClient.invalidateQueries({ queryKey: queryKeys.incidentDetail(incidentId) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.history(incidentId) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.history("all") });
    },
  });
}

export function useResumeIncidentMutation(incidentId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (actor: string) =>
      apiFetch(
        `/api/v1/incidents/${encodeURIComponent(incidentId)}/resume?actor=${encodeURIComponent(actor)}`,
        { method: "POST" }
      ),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.incidents() });
      void queryClient.invalidateQueries({ queryKey: queryKeys.incidentDetail(incidentId) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.history(incidentId) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.history("all") });
    },
  });
}

export function useClosureMutation(incidentId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: { actor: string; budget_consumed: number }) =>
      apiFetch(`/api/v1/incidents/${encodeURIComponent(incidentId)}/closure`, {
        method: "POST",
        body,
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.incidents() });
      void queryClient.invalidateQueries({ queryKey: queryKeys.incidentDetail(incidentId) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.history(incidentId) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.history("all") });
    },
  });
}
