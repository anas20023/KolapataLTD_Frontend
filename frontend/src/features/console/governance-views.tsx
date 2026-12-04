"use client";

import { useState } from "react";
import Link from "next/link";
import {
  Activity,
  AlertTriangle,
  Bot,
  Check,
  CheckSquare,
  Clock,
  FlaskConical,
  Lock,
  Play,
  Radio,
  ScrollText,
  Server,
  ShieldAlert,
  ShieldCheck,
  UserCheck,
  X,
} from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Progress } from "@/components/ui/progress";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/state-blocks";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import {
  useAgentRunDetailQuery,
  useAgentRunsQuery,
  useApprovalDecisionMutation,
  useApprovalsQuery,
  useAutonomousStatusQuery,
  useHistoryQuery,
  usePlatformMetricsQuery,
  usePlatformStatusQuery,
  useRunScenarioMutation,
  useScenariosQuery,
  useStartAgentRunMutation,
  useTakeoverAgentRunMutation,
  useTriggerAutonomousTickMutation,
  useUpdateAutonomousConfigMutation,
} from "@/features/console/queries";
import { DataSourceBanner } from "@/features/shared/data-source-banner";
import { ApiError } from "@/lib/api";
import { useSession } from "@/lib/auth-client";
import { formatBstDateTime } from "@/lib/format";

export function ApprovalsView() {
  const { data: session } = useSession();
  const approvalsQuery = useApprovalsQuery();
  const decisionMutation = useApprovalDecisionMutation();
  const [rationales, setRationales] = useState<Record<string, string>>({});
  const [conflictBanner, setConflictBanner] = useState<string | null>(null);

  if (approvalsQuery.isLoading) {
    return <LoadingState label="Loading approval queue..." rows={4} />;
  }

  const items = approvalsQuery.data?.items ?? [];

  async function submitDecision(
    incidentId: string,
    planId: string,
    approvalId: string,
    decision: "approve" | "reject"
  ) {
    setConflictBanner(null);
    try {
      await decisionMutation.mutateAsync({
        incidentId,
        planId,
        approvalId,
        decision,
        actor: session?.user?.email ?? "sre-demo",
        rationale: rationales[approvalId] || `Operator ${decision} in console`,
      });
    } catch (err) {
      if (err instanceof ApiError) {
        setConflictBanner(`${err.status} ${err.code}: ${err.message} ${err.detail}`);
      } else {
        setConflictBanner("Unexpected approval error.");
      }
    }
  }

  return (
    <div className="space-y-5">
      <div>
        <h1 className="flex items-center gap-2 text-lg font-semibold tracking-tight">
          <CheckSquare className="size-4 text-primary" aria-hidden="true" />
          Approvals &amp; Guardrails
        </h1>
        <p className="text-xs text-muted-foreground">
          Human authorization queue with action digests and explicit conflict enforcement
        </p>
      </div>

      <DataSourceBanner error={approvalsQuery.error} hasStaleData={items.length > 0} />

      {conflictBanner ? (
        <Alert variant="destructive">
          <AlertTriangle className="size-4" aria-hidden="true" />
          <AlertTitle className="text-xs font-semibold">Action Conflict / Refusal</AlertTitle>
          <AlertDescription className="text-xs">{conflictBanner}</AlertDescription>
        </Alert>
      ) : null}

      {approvalsQuery.error && items.length === 0 ? (
        <ErrorState
          title="Unable to load approvals"
          message={
            approvalsQuery.error instanceof Error
              ? approvalsQuery.error.message
              : "Backend unavailable"
          }
          onRetry={() => void approvalsQuery.refetch()}
        />
      ) : items.length === 0 ? (
        <EmptyState
          title="No pending approvals"
          description="No remediation plans currently require human sign-off."
        />
      ) : (
        <div className="space-y-3">
          {items.map((apr) => {
            const isBlocked = apr.status === "blocked";
            return (
              <Card key={apr.id}>
                <CardHeader className="pb-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      {isBlocked ? (
                        <Lock className="size-3.5 text-status-critical" aria-hidden="true" />
                      ) : (
                        <ShieldCheck className="size-3.5 text-primary" aria-hidden="true" />
                      )}
                      <CardTitle className="font-mono text-sm">
                        {apr.id} · {apr.action_type}
                      </CardTitle>
                      <Link
                        href={`/incidents/${apr.incident_id}`}
                        className="font-mono text-xs text-primary hover:underline"
                      >
                        {apr.incident_id}
                      </Link>
                      <Badge variant="outline" className="font-mono text-[10px]">
                        {apr.status.toUpperCase()}
                      </Badge>
                      <Badge variant="secondary" className="font-mono text-[10px]">
                        Role: {apr.required_role}
                      </Badge>
                    </div>
                    <span className="inline-flex items-center gap-1 font-mono text-xs text-muted-foreground tabular-nums">
                      <Clock className="size-3" aria-hidden="true" />
                      {formatBstDateTime(apr.requested_at)}
                    </span>
                  </div>
                  <CardDescription className="font-mono text-[11px]">
                    Target: {apr.target} · Digest: {apr.action_digest} · Plan v{apr.plan_version}
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-3 text-xs">
                  {apr.block_reason ? (
                    <div className="flex items-start gap-2 rounded-md border border-status-review/40 bg-status-review/5 p-2.5 text-foreground">
                      <ShieldAlert className="mt-0.5 size-3.5 shrink-0 text-status-review" aria-hidden="true" />
                      <span>{apr.block_reason}</span>
                    </div>
                  ) : null}

                  <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
                    <Input
                      value={rationales[apr.id] ?? ""}
                      onChange={(e) =>
                        setRationales((prev) => ({ ...prev, [apr.id]: e.target.value }))
                      }
                      placeholder="Enter operator rationale..."
                      className="h-8 text-xs"
                      aria-label={`Rationale for ${apr.id}`}
                    />
                    <div className="flex shrink-0 items-center gap-2">
                      <Button
                        type="button"
                        size="sm"
                        disabled={
                          decisionMutation.isPending ||
                          apr.status === "approved" ||
                          apr.status === "blocked"
                        }
                        onClick={() =>
                          void submitDecision(apr.incident_id, apr.plan_id, apr.id, "approve")
                        }
                      >
                        <Check className="size-3.5" aria-hidden="true" />
                        Approve
                      </Button>
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        disabled={decisionMutation.isPending || apr.status === "rejected"}
                        onClick={() =>
                          void submitDecision(apr.incident_id, apr.plan_id, apr.id, "reject")
                        }
                      >
                        <X className="size-3.5" aria-hidden="true" />
                        Reject
                      </Button>
                    </div>
                  </div>
                </CardContent>
              </Card>
            );
          })}
        </div>
      )}
    </div>
  );
}

export function AgentRunsView() {
  const { data: session } = useSession();
  const actor = session?.user?.email ?? "sre-operator";
  const runsQuery = useAgentRunsQuery();
  const startRunMutation = useStartAgentRunMutation();
  const takeoverMutation = useTakeoverAgentRunMutation();

  const [incidentIdInput, setIncidentIdInput] = useState("INC-001");
  const [adapterInput, setAdapterInput] = useState<"llm" | "rules" | "fault">("llm");
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null);
  const [actionMsg, setActionMsg] = useState<string | null>(null);
  const [actionErr, setActionErr] = useState<string | null>(null);

  const runDetailQuery = useAgentRunDetailQuery(selectedRunId);

  if (runsQuery.isLoading) {
    return <LoadingState label="Loading agent runs..." rows={3} />;
  }

  const items = runsQuery.data?.items ?? [];

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="flex items-center gap-2 text-lg font-semibold tracking-tight">
            <Bot className="size-4 text-primary" aria-hidden="true" />
            Agent Runs &amp; Budgets
          </h1>
          <p className="text-xs text-muted-foreground">
            Bounded reasoning runs, step/tool/token budgets, and adapter fallback status
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Input
            value={incidentIdInput}
            onChange={(e) => setIncidentIdInput(e.target.value)}
            placeholder="Incident ID (e.g. INC-001)"
            className="h-8 w-40 font-mono text-xs"
            aria-label="Incident ID for agent run"
          />
          <Select
            value={adapterInput}
            onValueChange={(v) => setAdapterInput((v as "llm" | "rules" | "fault") ?? "llm")}
          >
            <SelectTrigger className="h-8 w-28 text-xs" aria-label="Agent adapter">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="llm">llm</SelectItem>
              <SelectItem value="rules">rules</SelectItem>
              <SelectItem value="fault">fault</SelectItem>
            </SelectContent>
          </Select>
          <Button
            type="button"
            size="sm"
            disabled={startRunMutation.isPending || !incidentIdInput.trim()}
            onClick={() => {
              setActionErr(null);
              setActionMsg(null);
              void startRunMutation
                .mutateAsync({ incident_id: incidentIdInput.trim(), adapter: adapterInput })
                .then((run) => {
                  setActionMsg(`Started ${run.id} (${run.adapter}) for ${run.incident_id}.`);
                  setSelectedRunId(run.id);
                })
                .catch((err) => {
                  setActionErr(
                    err instanceof ApiError || err instanceof Error
                      ? err.message
                      : "Failed to start agent run"
                  );
                });
            }}
          >
            <Play className="size-3.5" aria-hidden="true" />
            Start Run
          </Button>
        </div>
      </div>

      {actionMsg ? (
        <Alert>
          <ShieldCheck className="size-4" aria-hidden="true" />
          <AlertTitle>Agent run updated</AlertTitle>
          <AlertDescription>{actionMsg}</AlertDescription>
        </Alert>
      ) : null}

      {actionErr ? (
        <Alert variant="destructive">
          <AlertTriangle className="size-4" aria-hidden="true" />
          <AlertTitle>Agent run action failed</AlertTitle>
          <AlertDescription>{actionErr}</AlertDescription>
        </Alert>
      ) : null}

      <DataSourceBanner error={runsQuery.error} hasStaleData={items.length > 0} />

      {runsQuery.error && items.length === 0 ? (
        <ErrorState
          title="Unable to load agent runs"
          message={runsQuery.error instanceof Error ? runsQuery.error.message : "Backend unavailable"}
          onRetry={() => void runsQuery.refetch()}
        />
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {items.map((run) => (
            <Card key={run.id}>
              <CardHeader className="pb-2">
                <div className="flex items-center justify-between gap-2">
                  <CardTitle className="flex items-center gap-2 font-mono text-sm">
                    <Bot className="size-3.5 text-primary" aria-hidden="true" />
                    <Link href={`/incidents/${run.incident_id}`} className="hover:underline">
                      {run.id} · {run.incident_id}
                    </Link>
                  </CardTitle>
                  <Badge variant="outline" className="font-mono text-[10px]">
                    {run.adapter} · {run.status}
                  </Badge>
                </div>
                <CardDescription className="font-mono text-[11px]">
                  Started {formatBstDateTime(run.started_at)}
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-3 text-xs">
                <div className="space-y-1">
                  <div className="flex justify-between font-mono tabular-nums">
                    <span className="text-muted-foreground">Steps</span>
                    <span>
                      {run.steps_used}/{run.max_steps}
                    </span>
                  </div>
                  <Progress value={(run.steps_used / run.max_steps) * 100} className="h-1.5" />
                </div>
                <div className="space-y-1">
                  <div className="flex justify-between font-mono tabular-nums">
                    <span className="text-muted-foreground">Tool calls</span>
                    <span>
                      {run.tool_calls_used}/{run.max_tool_calls}
                    </span>
                  </div>
                  <Progress
                    value={(run.tool_calls_used / run.max_tool_calls) * 100}
                    className="h-1.5"
                  />
                </div>
                <div className="space-y-1">
                  <div className="flex justify-between font-mono tabular-nums">
                    <span className="text-muted-foreground">Tokens</span>
                    <span>
                      {run.tokens_used.toLocaleString()}/{run.max_tokens.toLocaleString()}
                    </span>
                  </div>
                  <Progress value={(run.tokens_used / run.max_tokens) * 100} className="h-1.5" />
                </div>
                {run.termination_reason ? (
                  <p className="border-t border-border pt-2 text-muted-foreground">
                    {run.termination_reason}
                  </p>
                ) : null}
                <div className="flex flex-wrap items-center gap-2 border-t border-border pt-2">
                  <Button
                    type="button"
                    size="xs"
                    variant="outline"
                    onClick={() =>
                      setSelectedRunId((prev) => (prev === run.id ? null : run.id))
                    }
                  >
                    {selectedRunId === run.id ? "Hide Steps" : "Inspect Steps"}
                  </Button>
                  {run.status === "running" ? (
                    <Button
                      type="button"
                      size="xs"
                      variant="destructive"
                      disabled={takeoverMutation.isPending}
                      onClick={() => {
                        setActionErr(null);
                        setActionMsg(null);
                        void takeoverMutation
                          .mutateAsync({ agentRunId: run.id, actor })
                          .then(() => setActionMsg(`Human takeover recorded for ${run.id}.`))
                          .catch((err) =>
                            setActionErr(
                              err instanceof ApiError || err instanceof Error
                                ? err.message
                                : "Takeover failed"
                            )
                          );
                      }}
                    >
                      <UserCheck className="size-3" aria-hidden="true" />
                      Takeover
                    </Button>
                  ) : null}
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}

      {selectedRunId ? (
        <Card>
          <CardHeader className="pb-2">
            <div className="flex items-center justify-between">
              <CardTitle className="font-mono text-sm">
                Agent Trace · {selectedRunId}
              </CardTitle>
              <Button
                type="button"
                variant="ghost"
                size="xs"
                onClick={() => setSelectedRunId(null)}
              >
                Close
              </Button>
            </div>
          </CardHeader>
          <CardContent className="space-y-2 text-xs">
            {runDetailQuery.isLoading ? (
              <p className="text-muted-foreground">Loading trace steps...</p>
            ) : runDetailQuery.error ? (
              <p className="text-status-critical">
                {runDetailQuery.error instanceof Error
                  ? runDetailQuery.error.message
                  : "Unable to load steps"}
              </p>
            ) : (runDetailQuery.data?.steps ?? []).length === 0 ? (
              <p className="text-muted-foreground">No tool-calling steps recorded for this run.</p>
            ) : (
              (runDetailQuery.data?.steps ?? []).map((st, idx) => (
                <div
                  key={st.id ?? `${selectedRunId}-${idx}`}
                  className="rounded-md border border-border bg-muted/30 p-2.5 font-mono text-[11px]"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2 text-foreground">
                    <span>
                      Step {st.step_index ?? idx + 1}
                      {st.tool_name ? ` · ${st.tool_name}` : ""}
                    </span>
                    {typeof st.tokens === "number" ? (
                      <span className="text-muted-foreground">{st.tokens} tok</span>
                    ) : null}
                  </div>
                  {st.thought ? (
                    <p className="mt-1 whitespace-pre-wrap text-muted-foreground">{st.thought}</p>
                  ) : null}
                  {st.tool_args ? (
                    <pre className="mt-1 overflow-x-auto text-[10px] text-muted-foreground">
                      {JSON.stringify(st.tool_args)}
                    </pre>
                  ) : null}
                </div>
              ))
            )}
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}

export function AuditView() {
  const [entityId, setEntityId] = useState<string>("all");
  const [limit, setLimit] = useState<number>(20);
  const historyQuery = useHistoryQuery(entityId.trim() || "all", limit);

  if (historyQuery.isLoading) {
    return <LoadingState label="Loading audit trail..." rows={4} />;
  }

  const items = historyQuery.data?.items ?? [];

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="flex items-center gap-2 text-lg font-semibold tracking-tight">
            <ScrollText className="size-4 text-primary" aria-hidden="true" />
            Audit Trail
          </h1>
          <p className="text-xs text-muted-foreground">
            Append-only attribution, refusal, approval, and execution history
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Input
            value={entityId}
            onChange={(e) => setEntityId(e.target.value)}
            placeholder="Entity ID (all or INC-001)"
            className="h-8 w-44 font-mono text-xs"
            aria-label="Filter audit by entity ID"
          />
          <Select value={String(limit)} onValueChange={(v) => setLimit(Number(v ?? 20))}>
            <SelectTrigger className="h-8 w-24 text-xs" aria-label="Audit limit">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="20">20</SelectItem>
              <SelectItem value="50">50</SelectItem>
              <SelectItem value="100">100</SelectItem>
              <SelectItem value="200">200</SelectItem>
            </SelectContent>
          </Select>
        </div>
      </div>

      <DataSourceBanner error={historyQuery.error} hasStaleData={items.length > 0} />

      <div className="font-mono text-xs text-muted-foreground">
        Showing {items.length} event(s) (limit {limit})
      </div>

      {historyQuery.error && items.length === 0 ? (
        <ErrorState
          title="Unable to load audit trail"
          message={
            historyQuery.error instanceof Error
              ? historyQuery.error.message
              : "Backend unavailable"
          }
          onRetry={() => void historyQuery.refetch()}
        />
      ) : (
        <Card>
          <CardContent className="pt-4">
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Event</TableHead>
                    <TableHead>Entity</TableHead>
                    <TableHead>Actor</TableHead>
                    <TableHead>Summary</TableHead>
                    <TableHead>Timestamp (BST)</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {items.map((evt) => (
                    <TableRow key={evt.id}>
                      <TableCell className="whitespace-nowrap font-mono text-xs">
                        {evt.event_type}
                      </TableCell>
                      <TableCell className="whitespace-nowrap font-mono text-xs">
                        {evt.entity_id}
                      </TableCell>
                      <TableCell className="whitespace-nowrap font-mono text-xs">
                        {evt.actor}
                      </TableCell>
                      <TableCell className="min-w-[260px] max-w-md text-xs leading-relaxed">
                        {evt.summary}
                      </TableCell>
                      <TableCell className="whitespace-nowrap font-mono text-xs tabular-nums">
                        {formatBstDateTime(evt.timestamp)}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          </CardContent>
        </Card>
      )}
    </div>
  );
}

export function ScenariosView() {
  const scenariosQuery = useScenariosQuery();
  const runScenarioMutation = useRunScenarioMutation();
  const [adapter, setAdapter] = useState<"llm" | "rules" | "fault">("llm");
  const [launchInfo, setLaunchInfo] = useState<{
    simId: string;
    incidentId: string;
    agentRunId?: string | null;
  } | null>(null);
  const [launchError, setLaunchError] = useState<string | null>(null);

  if (scenariosQuery.isLoading) {
    return <LoadingState label="Loading scenarios..." rows={4} />;
  }

  const items = scenariosQuery.data?.items ?? [];

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="flex items-center gap-2 text-lg font-semibold tracking-tight">
            <FlaskConical className="size-4 text-primary" aria-hidden="true" />
            Scenario Catalog (A–R)
          </h1>
          <p className="text-xs text-muted-foreground">
            Reference challenge scenarios from Part I (corrected) and Part II
          </p>
        </div>
        <div className="flex items-center gap-2">
          <span className="text-xs text-muted-foreground">Simulation adapter:</span>
          <Select
            value={adapter}
            onValueChange={(v) => setAdapter((v as "llm" | "rules" | "fault") ?? "llm")}
          >
            <SelectTrigger className="h-8 w-28 text-xs" aria-label="Simulation adapter">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="llm">llm</SelectItem>
              <SelectItem value="rules">rules</SelectItem>
              <SelectItem value="fault">fault</SelectItem>
            </SelectContent>
          </Select>
        </div>
      </div>

      {launchInfo ? (
        <Alert>
          <ShieldCheck className="size-4" aria-hidden="true" />
          <AlertTitle>Simulation run launched ({launchInfo.simId})</AlertTitle>
          <AlertDescription className="flex flex-wrap items-center gap-2">
            <span>
              Created isolated incident{" "}
              <Link
                href={`/incidents/${launchInfo.incidentId}`}
                className="font-mono underline"
              >
                {launchInfo.incidentId}
              </Link>
              {launchInfo.agentRunId ? ` · Agent run ${launchInfo.agentRunId}` : ""}
            </span>
          </AlertDescription>
        </Alert>
      ) : null}

      {launchError ? (
        <Alert variant="destructive">
          <AlertTriangle className="size-4" aria-hidden="true" />
          <AlertTitle>Failed to launch simulation</AlertTitle>
          <AlertDescription>{launchError}</AlertDescription>
        </Alert>
      ) : null}

      <DataSourceBanner error={scenariosQuery.error} hasStaleData={items.length > 0} />

      {scenariosQuery.error && items.length === 0 ? (
        <ErrorState
          title="Unable to load scenarios"
          message={
            scenariosQuery.error instanceof Error
              ? scenariosQuery.error.message
              : "Backend unavailable"
          }
          onRetry={() => void scenariosQuery.refetch()}
        />
      ) : (
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
          {items.map((sc) => (
            <Card key={sc.id}>
              <CardHeader className="pb-2">
                <div className="flex items-center justify-between gap-2">
                  <CardTitle className="font-mono text-sm">
                    Scenario {sc.id}: {sc.title}
                  </CardTitle>
                  <Badge variant="outline" className="font-mono text-[10px]">
                    {sc.track}
                  </Badge>
                </div>
              </CardHeader>
              <CardContent className="space-y-2 text-xs">
                <p className="text-muted-foreground">{sc.summary}</p>
                <p className="font-mono text-[11px] text-foreground">
                  Signal: {sc.expected_signal}
                </p>
                <div className="pt-1">
                  <Button
                    type="button"
                    size="xs"
                    variant="outline"
                    disabled={runScenarioMutation.isPending}
                    onClick={() => {
                      setLaunchError(null);
                      setLaunchInfo(null);
                      void runScenarioMutation
                        .mutateAsync({
                          scenarioId: sc.id,
                          adapter,
                          auto_investigate: true,
                        })
                        .then((res) =>
                          setLaunchInfo({
                            simId: res.simulation_run.id,
                            incidentId: res.incident.id,
                            agentRunId: res.agent_run?.id ?? null,
                          })
                        )
                        .catch((err) =>
                          setLaunchError(
                            err instanceof ApiError || err instanceof Error
                              ? err.message
                              : "Simulation run failed"
                          )
                        );
                    }}
                  >
                    <Play className="size-3" aria-hidden="true" />
                    Launch Simulation
                  </Button>
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}

export function PlatformView() {
  const platformQuery = usePlatformStatusQuery();
  const metricsQuery = usePlatformMetricsQuery();
  const autoQuery = useAutonomousStatusQuery();
  const autoConfigMutation = useUpdateAutonomousConfigMutation();
  const autoTickMutation = useTriggerAutonomousTickMutation();
  const [tickResult, setTickResult] = useState<string | null>(null);
  const [tickError, setTickError] = useState<string | null>(null);

  if (platformQuery.isLoading) {
    return <LoadingState label="Loading platform health..." rows={3} />;
  }

  if (platformQuery.error && !platformQuery.data) {
    return (
      <ErrorState
        title="Unable to load platform status"
        message={
          platformQuery.error instanceof Error
            ? platformQuery.error.message
            : "Backend unavailable"
        }
        onRetry={() => void platformQuery.refetch()}
      />
    );
  }

  const p = platformQuery.data;
  if (!p) return null;

  return (
    <div className="space-y-5">
      <div>
        <h1 className="flex items-center gap-2 text-lg font-semibold tracking-tight">
          <Server className="size-4 text-primary" aria-hidden="true" />
          Platform Health
        </h1>
        <p className="text-xs text-muted-foreground">
          Self-observability across API replicas, worker lease, OTel Collector, and AI adapters
        </p>
      </div>

      <DataSourceBanner error={platformQuery.error} hasStaleData={Boolean(p)} />

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Card>
          <CardHeader className="pb-2">
            <CardDescription className="flex items-center justify-between text-xs">
              <span>Autonomy / Kill Switch</span>
              <ShieldCheck className="size-3.5 text-primary" aria-hidden="true" />
            </CardDescription>
            <CardTitle className="font-mono text-xl">
              {p.autonomy} / {p.kill_switch_engaged ? "ENGAGED" : "Ready"}
            </CardTitle>
          </CardHeader>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription className="flex items-center justify-between text-xs">
              <span>Worker Heartbeat / Queue</span>
              <Activity className="size-3.5 text-status-verified" aria-hidden="true" />
            </CardDescription>
            <CardTitle className="font-mono text-xl tabular-nums">
              {p.worker_heartbeat_age_s !== null ? `${p.worker_heartbeat_age_s}s` : "—"} /{" "}
              {p.queue_depth ?? "—"}
            </CardTitle>
          </CardHeader>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription className="flex items-center justify-between text-xs">
              <span>OTel Collector</span>
              <Radio className="size-3.5 text-status-info" aria-hidden="true" />
            </CardDescription>
            <CardTitle className="font-mono text-xl">{p.collector_status}</CardTitle>
          </CardHeader>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription className="flex items-center justify-between text-xs">
              <span>Reasoning Adapter</span>
              <Bot className="size-3.5 text-status-review" aria-hidden="true" />
            </CardDescription>
            <CardTitle className="font-mono text-xl">{p.llm_adapter_status}</CardTitle>
          </CardHeader>
        </Card>
      </div>

      <Card>
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
          <div>
            <CardTitle className="flex items-center gap-2 text-base">
              <Bot className="size-4 text-primary" aria-hidden="true" />
              Autonomous Simulator &amp; Incident Commander
            </CardTitle>
            <CardDescription className="text-xs">
              Continuous fault blueprint emission, independent monitoring, Gemini native tool calling &amp; verification
            </CardDescription>
          </div>
          {autoQuery.data ? (
            <Badge variant={autoQuery.data.enabled ? "default" : "secondary"} className="font-mono text-[10px]">
              {autoQuery.data.enabled ? "AUTONOMOUS: ACTIVE" : "AUTONOMOUS: PAUSED"} ·{" "}
              {autoQuery.data.worker_thread_alive ? "THREAD LIVE" : "ON-DEMAND"}
            </Badge>
          ) : null}
        </CardHeader>
        <CardContent className="space-y-3 text-xs">
          {autoQuery.data ? (
            <>
              <div className="grid gap-3 font-mono sm:grid-cols-4">
                <div>
                  <div className="text-[11px] text-muted-foreground">Logical Clock</div>
                  <div>{formatBstDateTime(autoQuery.data.logical_clock_utc)}</div>
                </div>
                <div>
                  <div className="text-[11px] text-muted-foreground">Mode / Interval</div>
                  <div>
                    {autoQuery.data.mode} / {autoQuery.data.interval_seconds}s
                  </div>
                </div>
                <div>
                  <div className="text-[11px] text-muted-foreground">Cycles / Pending</div>
                  <div>
                    {autoQuery.data.cycle_count} / {autoQuery.data.pending_monitoring_runs ?? 0}
                  </div>
                </div>
                <div>
                  <div className="text-[11px] text-muted-foreground">Active Sims</div>
                  <div>{autoQuery.data.active_simulation_runs ?? 0}</div>
                </div>
              </div>
              <p className="rounded border border-border bg-muted/30 px-2.5 py-1.5 font-mono text-[11px] text-muted-foreground">
                Last cycle: {autoQuery.data.last_summary}
              </p>
              <div className="flex flex-wrap items-center gap-2">
                <Select
                  value={autoQuery.data.mode}
                  onValueChange={(v) => {
                    if (!v) return;
                    void autoConfigMutation.mutateAsync({
                      mode: v as "randomized" | "sequential" | "scheduled" | "manual",
                    });
                  }}
                >
                  <SelectTrigger className="h-8 w-36 text-xs" aria-label="Simulator mode">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="sequential">sequential</SelectItem>
                    <SelectItem value="randomized">randomized</SelectItem>
                    <SelectItem value="scheduled">scheduled</SelectItem>
                    <SelectItem value="manual">manual</SelectItem>
                  </SelectContent>
                </Select>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  disabled={autoConfigMutation.isPending}
                  onClick={() =>
                    void autoConfigMutation.mutateAsync({
                      enabled: !autoQuery.data?.enabled,
                    })
                  }
                >
                  {autoQuery.data.enabled ? "Pause Autonomous Loop" : "Resume Autonomous Loop"}
                </Button>
                <Button
                  type="button"
                  size="sm"
                  disabled={autoTickMutation.isPending}
                  onClick={() => {
                    setTickError(null);
                    setTickResult(null);
                    void autoTickMutation
                      .mutateAsync({ emit_baseline: true, force_inject: false })
                      .then((res) => setTickResult(`Cycle #${res.cycle}: ${res.summary}`))
                      .catch((err) =>
                        setTickError(err instanceof Error ? err.message : "Tick failed")
                      );
                  }}
                >
                  <Play className="size-3.5" aria-hidden="true" />
                  Run Monitor/Commander Tick
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  disabled={autoTickMutation.isPending}
                  onClick={() => {
                    setTickError(null);
                    setTickResult(null);
                    void autoTickMutation
                      .mutateAsync({ emit_baseline: true, force_inject: true })
                      .then((res) => setTickResult(`Cycle #${res.cycle} (injected): ${res.summary}`))
                      .catch((err) =>
                        setTickError(err instanceof Error ? err.message : "Fault injection tick failed")
                      );
                  }}
                >
                  Inject Next Fault &amp; Tick
                </Button>
              </div>
            </>
          ) : (
            <p className="text-muted-foreground">
              {autoQuery.isLoading ? "Loading autonomous subsystem..." : "Autonomous endpoint unavailable."}
            </p>
          )}
          {tickResult ? (
            <Alert>
              <ShieldCheck className="size-4" aria-hidden="true" />
              <AlertTitle>Autonomous Cycle Complete</AlertTitle>
              <AlertDescription className="font-mono text-xs">{tickResult}</AlertDescription>
            </Alert>
          ) : null}
          {tickError ? (
            <Alert variant="destructive">
              <AlertTriangle className="size-4" aria-hidden="true" />
              <AlertTitle>Autonomous Cycle Error</AlertTitle>
              <AlertDescription>{tickError}</AlertDescription>
            </Alert>
          ) : null}
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
          <CardTitle className="text-base">API Replicas &amp; OpenAPI</CardTitle>
          <a
            href="/api/backend/openapi.json"
            target="_blank"
            rel="noreferrer"
            className="font-mono text-xs text-primary hover:underline"
          >
            GET /openapi.json
          </a>
        </CardHeader>
        <CardContent className="flex flex-wrap gap-3">
          {p.api_instances.map((inst) => (
            <Badge key={inst.id} variant="outline" className="gap-1.5 font-mono text-xs">
              <Server className="size-3 text-status-verified" aria-hidden="true" />
              {inst.id}: {inst.status}
            </Badge>
          ))}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Prometheus Metrics (GET /metrics)</CardTitle>
          <CardDescription className="text-xs">
            Live OpenMetrics exposition from the backend
          </CardDescription>
        </CardHeader>
        <CardContent>
          {metricsQuery.isLoading ? (
            <LoadingState label="Loading /metrics..." rows={2} />
          ) : metricsQuery.error ? (
            <ErrorState
              title="Unable to load /metrics"
              message={
                metricsQuery.error instanceof Error
                  ? metricsQuery.error.message
                  : "Metrics unavailable"
              }
              onRetry={() => void metricsQuery.refetch()}
            />
          ) : (
            <pre className="overflow-x-auto rounded-md border border-border bg-muted/40 p-3 font-mono text-xs text-foreground">
              {metricsQuery.data}
            </pre>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
