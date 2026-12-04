export const queryKeys = {
  services: ["services"] as const,
  slo: (serviceId?: string) => ["slo", serviceId ?? "all"] as const,
  observations: (filters?: { kind?: string; service?: string; limit?: number }) =>
    ["observations", filters ?? {}] as const,
  incidents: (filters?: {
    severity?: string;
    status?: string;
    service?: string;
    page?: number;
    page_size?: number;
  }) => ["incidents", filters ?? {}] as const,
  incidentDetail: (id: string) => ["incidents", "detail", id] as const,
  revisions: (filters?: { source?: string; object_name?: string; limit?: number }) =>
    ["revisions", filters ?? {}] as const,
  history: (entityId: string, limit?: number) =>
    ["history", entityId, limit ?? 50] as const,
  topology: ["topology"] as const,
  approvals: ["approvals"] as const,
  agentRuns: ["agent", "runs"] as const,
  agentRunDetail: (id: string) => ["agent", "runs", "detail", id] as const,
  platformStatus: ["platform", "status"] as const,
  platformMetrics: ["platform", "metrics"] as const,
  autonomousStatus: ["autonomous", "status"] as const,
  autonomousFeed: ["autonomous", "feed"] as const,
  alerts: ["alerts"] as const,
  scenarios: ["scenarios"] as const,
};
