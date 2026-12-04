export const queryKeys = {
  services: ["services"] as const,
  slo: (serviceId?: string) => ["slo", serviceId ?? "all"] as const,
  observations: (filters?: { kind?: string; service?: string }) =>
    ["observations", filters ?? {}] as const,
  incidents: (filters?: { severity?: string; status?: string; service?: string }) =>
    ["incidents", filters ?? {}] as const,
  incidentDetail: (id: string) => ["incidents", "detail", id] as const,
  revisions: (source?: string) => ["revisions", source ?? "all"] as const,
  history: (entityId: string) => ["history", entityId] as const,
  topology: ["topology"] as const,
  approvals: ["approvals"] as const,
  agentRuns: ["agent", "runs"] as const,
  platformStatus: ["platform", "status"] as const,
  alerts: ["alerts"] as const,
  scenarios: ["scenarios"] as const,
};
