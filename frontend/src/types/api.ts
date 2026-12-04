// Provisional TypeScript contracts aligned with shared/API_CONTRACT.md and pset_final-main/docs/API.md.
// Replace or re-export from src/types/api.generated.ts once backend OpenAPI is frozen.

export type Severity = "SEV-1" | "SEV-2" | "SEV-3";

export type IncidentStatus =
  | "DETECTED"
  | "ATTRIBUTING"
  | "ATTRIBUTED"
  | "NEEDS_REVIEW"
  | "PLANNING"
  | "AWAITING_APPROVAL"
  | "EXECUTING"
  | "VERIFYING"
  | "RESOLVED"
  | "ESCALATED";

export type ReviewStatus =
  | "NONE"
  | "PENDING_REVIEW"
  | "HUMAN_CONFIRMED"
  | "HUMAN_CORRECTED"
  | "HUMAN_DECLINED";

export type AutonomyLevel = "L0" | "L1" | "L2" | "L3";

export type DataSourceKind = "mock" | "fixture" | "live" | "degraded";

export interface ApiErrorBody {
  error: string;
  message: string;
  detail: string;
  fields?: Record<string, string>;
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  next_cursor: string | null;
  source: DataSourceKind;
}

export interface ServiceDto {
  id: string;
  name: string;
  owner: string;
  tier: "edge" | "core" | "off-edge";
  edge_member: boolean;
  replicas_ready: number;
  replicas_desired: number;
  request_rate_rps: number;
  user_visible_error_rate: number | null;
  internal_error_rate: number | null;
  burn_1h: number | null;
  burn_6h: number | null;
  excluded_count: number;
  readiness: "ready" | "degraded" | "down";
}

export interface SloWindowDto {
  window: "1h/5m" | "6h/30m" | "24h/2h" | "3d/6h";
  burn_rate: number | null;
  threshold: number;
  sufficient_data: boolean;
  note?: string;
}

export interface SloServiceDto {
  service_id: string;
  objective: number;
  remaining_budget_pct: number;
  raw_sli: number | null;
  corrected_sli: number | null;
  numerator_good: number;
  denominator_total: number;
  exclusions: {
    kind: string;
    count: number;
    counterfactual_sli: number | null;
  }[];
  windows: SloWindowDto[];
}

export interface IncidentStageResult {
  stage:
    | "Collect"
    | "Observe"
    | "Correlate"
    | "Attribute"
    | "Decide"
    | "Remediate"
    | "Verify"
    | "Learn";
  status: "done" | "active" | "held" | "skipped" | "failed" | "pending";
  note?: string;
}

export interface AttributionCandidateDto {
  id: string;
  target_id: string;
  object_kind: string;
  object_name: string;
  field: string | null;
  previous_value: string | null;
  current_value: string | null;
  change_id: string | null;
  mechanism: string;
  confidence_band: "high" | "medium" | "low";
  support_ids: string[];
  contradict_ids: string[];
  ruled_out: string[];
  summary: string;
}

export interface IncidentSummaryDto {
  id: string;
  scenario_id: string | null;
  summary: string;
  severity: Severity;
  severity_reason: string;
  status: IncidentStatus;
  review_status: ReviewStatus;
  version: number;
  primary_service: string;
  affected_route: string;
  cause_vs_symptom: string;
  owner: string;
  alert_count: number;
  source: DataSourceKind;
  detected_at: string;
  updated_at: string;
}

export interface IncidentDetailDto extends IncidentSummaryDto {
  run_id: string;
  autonomy: AutonomyLevel;
  stage_results: IncidentStageResult[];
  slo: {
    raw_sli: number | null;
    corrected_sli: number | null;
    numerator_good: number;
    denominator_total: number;
    burn_1h: number | null;
    excluded_canary: number;
    excluded_shed: number;
  };
  impact: {
    affected_journeys: string[];
    affected_routes: string[];
    affected_pods: string[];
    edge_error_rate: number | null;
    internal_error_rate: number | null;
    retry_attempts: number;
    failed_attempts: number;
    attempts_per_failed_request: number | null;
    load_amplification: number | null;
  };
  attribution: {
    candidates: AttributionCandidateDto[];
    evidence_gaps: string[];
    review_question: string | null;
  };
  plan: {
    id: string;
    version: number;
    ladder_level: string;
    action_type: string;
    target_id: string;
    arguments: Record<string, unknown>;
    reversibility: "reversible" | "conditional" | "irreversible";
    idempotency_class: "idempotent" | "non-idempotent";
    guard_outcomes: { guard: string; status: "pass" | "hold" | "refuse"; reason: string }[];
  } | null;
  actions: {
    id: string;
    idempotency_key: string;
    action_type: string;
    target: string;
    status: "pending" | "executed" | "refused" | "replayed";
    dry_run: boolean;
    reason?: string;
    executed_at: string;
  }[];
  verification: {
    cause_removed: boolean;
    symptom_resolved: boolean;
    hold_seconds_remaining: number;
    summary: string;
  } | null;
  agent_run_id: string | null;
  permitted_commands: string[];
}

export interface ObservationDto {
  id: string;
  kind: "metric" | "log" | "span";
  service: string;
  timestamp: string;
  summary: string;
  query_text: string;
  attributes: Record<string, string | number | boolean>;
  trace_id?: string;
}

export interface RevisionDto {
  id: string;
  source: "git" | "gitops" | "k8s_audit" | "feature_flag";
  object_kind: string;
  object_name: string;
  author: string;
  merged_by: string | null;
  committed_at: string;
  merged_at: string | null;
  synced_at: string | null;
  is_emergency: boolean;
  change_record: string | null;
  message: string;
  diff_before: string;
  diff_after: string;
}

export interface TopologyNodeDto {
  id: string;
  label: string;
  tier: "edge" | "core" | "off-edge";
  status: "healthy" | "degraded" | "critical";
  rps: number;
  error_rate: number | null;
}

export interface TopologyEdgeDto {
  id: string;
  source: string;
  target: string;
  protocol: string;
  rps: number;
  note?: string;
}

export interface TopologyDto {
  nodes: TopologyNodeDto[];
  edges: TopologyEdgeDto[];
  source: DataSourceKind;
}

export interface ApprovalDto {
  id: string;
  incident_id: string;
  plan_id: string;
  plan_version: number;
  action_digest: string;
  target: string;
  action_type: string;
  risk_level: "low" | "medium" | "high" | "blocked";
  required_role: string;
  status: "pending" | "approved" | "rejected" | "blocked";
  block_reason: string | null;
  requested_at: string;
}

export interface AgentRunDto {
  id: string;
  incident_id: string;
  adapter: "llm" | "rules" | "fault";
  status: "running" | "completed" | "halted" | "taken_over";
  steps_used: number;
  max_steps: number;
  tool_calls_used: number;
  max_tool_calls: number;
  tokens_used: number;
  max_tokens: number;
  termination_reason: string | null;
  started_at: string;
}

export interface HistoryEventDto {
  id: string;
  entity_id: string;
  event_type: string;
  actor: string;
  timestamp: string;
  summary: string;
  evidence_ids: string[];
}

export interface AlertDto {
  id: string;
  name: string;
  severity: Severity;
  state: "firing" | "cleared";
  condition: string;
  window: string;
  evidence_id: string;
  fired_at: string;
}

export interface ScenarioDto {
  id: string;
  title: string;
  track: "corrected-part1" | "advanced-part2" | "agentic";
  summary: string;
  expected_signal: string;
}

export interface PlatformStatusDto {
  mode: DataSourceKind;
  autonomy: AutonomyLevel;
  kill_switch_engaged: boolean;
  api_instances: { id: string; status: "ready" | "down" }[];
  worker_heartbeat_age_s: number;
  queue_depth: number;
  collector_status: "healthy" | "degraded";
  llm_adapter_status: "healthy" | "degraded" | "rules-fallback";
  updated_at: string;
}

export interface StreamEventDto {
  id: string;
  type: "incident.updated" | "alert.updated" | "platform.updated" | "heartbeat";
  timestamp: string;
  payload: Record<string, unknown>;
}
