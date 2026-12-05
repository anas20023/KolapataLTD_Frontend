// Frontend view DTOs + raw backend envelope/response contracts aligned with:
// - backend/src/cha_bagan/adapters/api.py
// - backend/src/cha_bagan/adapters/api_schemas.py
// - backend/docs/postman/cha-bagan-ops-ai.postman_collection.json

export type Severity = "SEV-1" | "SEV-2" | "SEV-3" | "UNATTRIBUTED";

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

// Standardized backend envelope ({ success, data, meta, error })
export interface BackendPaginationMeta {
  page?: number | null;
  page_size: number;
  total_items?: number | null;
  total_pages?: number | null;
  has_next: boolean;
  has_previous: boolean;
  next_cursor?: string | null;
}

export interface BackendApiMeta {
  request_id: string;
  timestamp: string;
  api_version: string;
  pagination?: BackendPaginationMeta | null;
}

export interface BackendErrorDetail {
  field?: string;
  issue?: string;
  type?: string;
  [key: string]: unknown;
}

export interface BackendErrorBody {
  code: string;
  message: string;
  details: BackendErrorDetail[];
}

export interface BackendEnvelope<T> {
  success: boolean;
  data: T;
  meta: BackendApiMeta;
  error: BackendErrorBody | null;
}

export interface BackendServicesPayload {
  edge_service: string | null;
  edge_path_services: string[];
  off_path_services: string[];
}

export interface BackendSloPayload {
  slo?: {
    edge_service?: string;
    objective?: number;
    page_threshold?: number;
    windows?: Array<Record<string, unknown>>;
    exclusions?: Record<string, unknown> | Array<Record<string, unknown>>;
    [key: string]: unknown;
  };
  [key: string]: unknown;
}

export interface BackendObservationRow {
  id: string;
  kind: "metric" | "log" | "span";
  service: string;
  timestamp: string;
  payload: Record<string, unknown>;
}

export interface BackendRevisionRow {
  id: string;
  repository: string;
  path: string;
  object_kind: string;
  object_name: string;
  field: string;
  previous_value: string;
  current_value: string;
  commit_sha: string;
  author: string;
  committed_at: string;
  message: string;
  is_emergency: boolean;
}

export interface BackendIncidentSummary {
  id: string;
  summary: string;
  severity: Severity;
  status: IncidentStatus;
  error_budget_consumed: number;
}

export interface BackendIncidentDetail extends BackendIncidentSummary {
  severity_reason: string;
  attributed_cause: {
    object_kind?: string;
    object_name?: string;
    field?: string;
    previous_value?: string;
    current_value?: string;
    change_event?: string;
    failure_mode?: string;
    ruled_out?: string[];
  } | null;
  blast_radius: string[];
  error_budget_remaining: number;
}

export interface BackendHistoryRow {
  id: string;
  entity_id: string;
  event_type: string;
  actor: string;
  timestamp: string;
  note: string;
}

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
  pagination?: BackendPaginationMeta | null;
}

export interface ServiceDto {
  id: string;
  name: string;
  owner: string;
  tier: "edge" | "core" | "off-edge";
  edge_member: boolean;
  replicas_ready: number | null;
  replicas_desired: number | null;
  request_rate_rps: number | null;
  user_visible_error_rate: number | null;
  internal_error_rate: number | null;
  burn_1h: number | null;
  burn_6h: number | null;
  excluded_count: number | null;
  readiness: "ready" | "degraded" | "down" | "unknown";
}

export interface SloWindowDto {
  window: string;
  burn_rate: number | null;
  threshold: number;
  sufficient_data: boolean;
  note?: string;
}

export interface SloServiceDto {
  service_id: string;
  objective: number;
  remaining_budget_pct: number | null;
  raw_sli: number | null;
  corrected_sli: number | null;
  numerator_good: number | null;
  denominator_total: number | null;
  exclusions: {
    kind: string;
    count: number | null;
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
  alert_count: number | null;
  error_budget_consumed: number;
  source: DataSourceKind;
  detected_at: string | null;
  updated_at: string | null;
}

export interface IncidentDetailDto extends IncidentSummaryDto {
  run_id: string;
  autonomy: AutonomyLevel;
  blast_radius: string[];
  error_budget_remaining: number;
  stage_results: IncidentStageResult[];
  slo: {
    raw_sli: number | null;
    corrected_sli: number | null;
    numerator_good: number | null;
    denominator_total: number | null;
    burn_1h: number | null;
    excluded_canary: number | null;
    excluded_shed: number | null;
  };
  impact: {
    affected_journeys: string[];
    affected_routes: string[];
    affected_pods: string[];
    edge_error_rate: number | null;
    internal_error_rate: number | null;
    retry_attempts: number | null;
    failed_attempts: number | null;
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
  repository?: string;
  path?: string;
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
  status: "healthy" | "degraded" | "critical" | "unknown";
  rps: number | null;
  error_rate: number | null;
}

export interface TopologyEdgeDto {
  id: string;
  source: string;
  target: string;
  protocol: string;
  rps: number | null;
  status?: "healthy" | "degraded" | "critical";
  note?: string | null;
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
  worker_heartbeat_age_s: number | null;
  queue_depth: number | null;
  collector_status: "healthy" | "degraded" | "unknown";
  llm_adapter_status: "healthy" | "degraded" | "rules-fallback" | "unknown";
  updated_at: string;
}

export interface AgentRunStepDto {
  id?: string;
  step_index: number;
  thought?: string | null;
  tool_name?: string | null;
  tool_args?: Record<string, unknown> | null;
  tool_result?: Record<string, unknown> | string | null;
  tokens?: number;
  created_at?: string;
}

export interface AgentRunDetailDto extends AgentRunDto {
  steps: AgentRunStepDto[];
}

export interface SimulationRunDto {
  id: string;
  scenario_id: string;
  incident_id: string;
  adapter: "llm" | "rules" | "fault";
  status: string;
  started_at?: string;
  completed_at?: string | null;
}

export interface ScenarioRunResponseDto {
  simulation_run: SimulationRunDto;
  incident: IncidentDetailDto;
  agent_run: AgentRunDto | null;
}

export interface AutonomousStatusDto {
  enabled: boolean;
  mode: "randomized" | "sequential" | "scheduled" | "manual";
  interval_seconds: number;
  sequential_cursor: number;
  logical_clock_utc: string;
  last_fault_at: string | null;
  cycle_count: number;
  last_summary: string;
  pending_monitoring_runs?: number;
  active_simulation_runs?: number;
  worker_thread_alive?: boolean;
  smtp?: {
    configured: boolean;
    host: string | null;
    port: number;
    from_email: string | null;
    recipients_count: number;
    use_tls: boolean;
    use_ssl: boolean;
  };
}

export interface AutonomousTickResponseDto {
  cycle: number;
  simulator: {
    sim_clock_utc: string;
    baseline_count: number;
    post_action_ticks: string[];
    injected_run_id: string | null;
  };
  detected_incidents: string[];
  commander: {
    investigated: string[];
    planned: string[];
    executed: string[];
    verified: string[];
  };
  outbox_processed: number;
  summary: string;
}

export interface AutonomousFeedItemDto {
  run_id: string;
  incident_id: string;
  summary: string;
  severity: Severity;
  status: IncidentStatus;
  created_at: string;
  attributed_cause: Record<string, unknown> | null;
  agent_run: {
    id: string;
    adapter: string;
    status: string;
    steps_used: number;
    termination_reason?: string;
    injection_flags?: string[];
  } | null;
  plan: {
    id: string;
    action: string;
    target: string;
    requires_approval: boolean;
    approval_state: string;
    rationale: string | null;
  } | null;
  action: {
    id: string;
    action: string;
    status: string;
    details: Record<string, unknown>;
  } | null;
  verification: {
    recovered: boolean;
    cause_removed: boolean;
    symptom_resolved: boolean;
    summary: string;
  } | null;
}

export interface StreamEventDto {
  id: string;
  type: "incident.updated" | "alert.updated" | "platform.updated" | "heartbeat";
  timestamp: string;
  payload: Record<string, unknown>;
}
