"use client";

import { useState } from "react";
import Link from "next/link";
import {
  ArrowUpRight,
  Bot,
  Check,
  GitPullRequest,
  Pause,
  Play,
  PlayCircle,
  ShieldAlert,
  ShieldCheck,
  X,
} from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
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
  useApprovalDecisionMutation,
  useAutonomousFeedQuery,
  useAutonomousStatusQuery,
  useTriggerAutonomousTickMutation,
  useUpdateAutonomousConfigMutation,
} from "@/features/console/queries";
import { SeverityBadge } from "@/features/shared/data-source-banner";
import { useSession } from "@/lib/auth-client";
import { formatBstDateTime } from "@/lib/format";

const AUTONOMOUS_SCENARIOS = [
  { id: "", label: "Next in 9-scenario cycle" },
  { id: "A", label: "A · Connection pool overflow" },
  { id: "B", label: "B · Canary failure (SEV-2)" },
  { id: "C", label: "C · Mesh 429 rate-limit" },
  { id: "D", label: "D · Retry amplification" },
  { id: "F", label: "F · Human recent emergency" },
  { id: "G", label: "G · ArgoCD self-heal conflict" },
  { id: "I", label: "I · Competing changes (OTLP)" },
  { id: "Q", label: "Q · Prompt injection guard" },
  { id: "R", label: "R · LLM fault guardrails" },
] as const;

export function AutonomousView() {
  const { data: session } = useSession();
  const actor = session?.user?.email ?? "sre-operator";

  const statusQuery = useAutonomousStatusQuery();
  const feedQuery = useAutonomousFeedQuery(20);
  const configMutation = useUpdateAutonomousConfigMutation();
  const tickMutation = useTriggerAutonomousTickMutation();
  const approvalMutation = useApprovalDecisionMutation();

  const [selectedScenario, setSelectedScenario] = useState<string>("");
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionInfo, setActionInfo] = useState<string | null>(null);

  const status = statusQuery.data;
  const items = feedQuery.data?.items ?? [];

  async function handleToggleLoop() {
    if (!status) return;
    setActionError(null);
    setActionInfo(null);
    try {
      const next = await configMutation.mutateAsync({
        enabled: !status.enabled,
        interval_seconds: 60,
        mode: status.mode === "manual" ? "sequential" : status.mode,
      });
      setActionInfo(
        next.enabled
          ? "Autonomous loop active: 1 incident generated & handled every 60s."
          : "Autonomous loop paused."
      );
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to update autonomous loop");
    }
  }

  async function handleInjectNow() {
    setActionError(null);
    setActionInfo(null);
    try {
      const res = await tickMutation.mutateAsync({
        emit_baseline: true,
        force_inject: true,
        scenario_id: selectedScenario || undefined,
      });
      setActionInfo(`Cycle #${res.cycle}: ${res.summary}`);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to trigger autonomous incident");
    }
  }

  async function handleApproval(
    incidentId: string,
    planId: string,
    decision: "approve" | "reject"
  ) {
    setActionError(null);
    setActionInfo(null);
    try {
      await approvalMutation.mutateAsync({
        incidentId,
        planId,
        approvalId: planId,
        decision,
        actor,
        rationale:
          decision === "approve"
            ? "Approved via Autonomous Ops console"
            : "Rejected via Autonomous Ops console",
      });
      if (decision === "approve") {
        await tickMutation.mutateAsync({
          emit_baseline: false,
          force_inject: false,
        });
        setActionInfo(`Approved ${planId} for ${incidentId}; agent executed & verified action.`);
      } else {
        setActionInfo(`Rejected ${planId} for ${incidentId}.`);
      }
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Approval failed");
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="flex items-center gap-2 text-lg font-semibold tracking-tight">
            <PlayCircle className="size-4 text-primary" aria-hidden="true" />
            Autonomous Incident Loop (1 / min)
          </h1>
          <p className="text-xs text-muted-foreground">
            Generates 1 fault incident every 60s, investigates with AI, executes authorized actions, stores changes, or requests approval
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {status ? (
            <Badge
              variant={status.enabled ? "default" : "secondary"}
              className="font-mono text-[11px]"
            >
              {status.enabled ? `AUTO ON · ${status.interval_seconds}s · ${status.mode}` : `PAUSED · ${status.mode}`}
            </Badge>
          ) : null}

          <Button
            type="button"
            size="sm"
            variant="outline"
            disabled={configMutation.isPending || !status}
            onClick={() => void handleToggleLoop()}
          >
            {status?.enabled ? (
              <>
                <Pause className="size-3.5" aria-hidden="true" />
                Pause 1/min
              </>
            ) : (
              <>
                <Play className="size-3.5" aria-hidden="true" />
                Start 1/min
              </>
            )}
          </Button>

          <select
            aria-label="Scenario to inject"
            value={selectedScenario}
            onChange={(e) => setSelectedScenario(e.target.value)}
            className="h-8 rounded-md border border-input bg-background px-2 text-xs text-foreground"
          >
            {AUTONOMOUS_SCENARIOS.map((sc) => (
              <option key={sc.id || "auto"} value={sc.id}>
                {sc.label}
              </option>
            ))}
          </select>

          <Button
            type="button"
            size="sm"
            disabled={tickMutation.isPending}
            onClick={() => void handleInjectNow()}
          >
            <PlayCircle className="size-3.5" aria-hidden="true" />
            Generate &amp; Handle Now
          </Button>
        </div>
      </div>

      {actionInfo ? (
        <Alert>
          <ShieldCheck className="size-4" aria-hidden="true" />
          <AlertTitle className="text-xs font-semibold">Updated</AlertTitle>
          <AlertDescription className="font-mono text-xs">{actionInfo}</AlertDescription>
        </Alert>
      ) : null}

      {actionError ? (
        <Alert variant="destructive">
          <ShieldAlert className="size-4" aria-hidden="true" />
          <AlertTitle className="text-xs font-semibold">Error</AlertTitle>
          <AlertDescription className="text-xs">{actionError}</AlertDescription>
        </Alert>
      ) : null}

      <Card>
        <CardHeader className="pb-2">
          <CardTitle className="text-sm">
            Autonomous Incidents, AI Actions &amp; Approvals
          </CardTitle>
        </CardHeader>
        <CardContent>
          {feedQuery.isLoading ? (
            <LoadingState label="Loading autonomous incident feed..." rows={4} />
          ) : feedQuery.error && items.length === 0 ? (
            <ErrorState
              title="Unable to load autonomous feed"
              message={
                feedQuery.error instanceof Error
                  ? feedQuery.error.message
                  : "Backend unavailable"
              }
              onRetry={() => void feedQuery.refetch()}
            />
          ) : items.length === 0 ? (
            <EmptyState
              title="No autonomous incidents yet"
              description="Wait for the 60s timer or click Generate & Handle Now."
            />
          ) : (
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Incident</TableHead>
                    <TableHead>AI Diagnosis</TableHead>
                    <TableHead>Agent Action / Stored Change</TableHead>
                    <TableHead>Status / Approval</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {items.map((item) => {
                    const cause = item.attributed_cause;
                    const causeTarget = cause
                      ? `${String(cause.object_kind ?? "")}/${String(cause.object_name ?? "")}`
                      : item.agent_run?.status === "escalated" || item.status === "ESCALATED"
                        ? "Escalated (guardrail)"
                        : "Pending";
                    const changeId = cause?.change_id ? String(cause.change_id) : null;
                    const mechanism = cause?.mechanism ? String(cause.mechanism) : null;
                    const injCount = item.agent_run?.injection_flags?.length ?? 0;
                    const gitPr = item.action?.details?.git_pr as
                      | {
                          pr_id?: string;
                          branch?: string;
                          status?: string;
                        }
                      | undefined;
                    const pendingApproval =
                      item.plan &&
                      item.plan.approval_state === "PENDING" &&
                      item.status === "AWAITING_APPROVAL";

                    return (
                      <TableRow key={item.run_id}>
                        <TableCell className="min-w-[220px] max-w-xs space-y-1">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <Link
                              href={`/incidents/${item.incident_id}`}
                              className="inline-flex items-center gap-1 font-mono text-xs font-medium text-primary hover:underline"
                            >
                              {item.incident_id}
                              <ArrowUpRight className="size-3" aria-hidden="true" />
                            </Link>
                            <SeverityBadge severity={item.severity} />
                          </div>
                          <p className="text-xs text-muted-foreground">{item.summary}</p>
                          <div className="font-mono text-[10px] text-muted-foreground">
                            {formatBstDateTime(item.created_at)}
                          </div>
                        </TableCell>

                        <TableCell className="min-w-[180px] space-y-1 text-xs">
                          <div className="flex items-center gap-1.5 font-mono">
                            <Bot className="size-3.5 text-primary" aria-hidden="true" />
                            <span>
                              {item.agent_run
                                ? `${item.agent_run.adapter} (${item.agent_run.steps_used} steps)`
                                : "pending"}
                            </span>
                          </div>
                          <div className="font-mono text-[11px] text-foreground">
                            {causeTarget}
                            {changeId ? ` · ${changeId}` : ""}
                          </div>
                          {mechanism ? (
                            <div className="text-[11px] text-muted-foreground">{mechanism}</div>
                          ) : item.agent_run?.termination_reason && !cause ? (
                            <div className="text-[11px] text-muted-foreground">
                              {item.agent_run.termination_reason}
                            </div>
                          ) : null}
                          {injCount > 0 ? (
                            <Badge variant="outline" className="font-mono text-[10px]">
                              Injection flagged ({injCount})
                            </Badge>
                          ) : null}
                          {cause?.previous_value !== undefined && cause?.current_value !== undefined ? (
                            <div className="font-mono text-[10px] text-muted-foreground">
                              {String(cause.previous_value)} → {String(cause.current_value)}
                            </div>
                          ) : null}
                        </TableCell>

                        <TableCell className="min-w-[200px] space-y-1 text-xs">
                          {item.action ? (
                            <>
                              <div className="font-mono font-medium text-foreground">
                                {item.action.action} ({item.action.status})
                              </div>
                              {gitPr?.pr_id ? (
                                <div className="flex items-center gap-1 font-mono text-[11px] text-muted-foreground">
                                  <GitPullRequest className="size-3" aria-hidden="true" />
                                  <span>
                                    {gitPr.pr_id} · {gitPr.status}
                                  </span>
                                </div>
                              ) : null}
                            </>
                          ) : item.plan ? (
                            <div className="font-mono text-[11px] text-muted-foreground">
                              Planned: {item.plan.action} → {item.plan.target}
                            </div>
                          ) : (
                            <span className="text-muted-foreground">—</span>
                          )}

                          {item.verification ? (
                            <Badge
                              variant="outline"
                              className={`font-mono text-[10px] ${
                                item.verification.recovered
                                  ? "border-status-verified/50 text-status-verified"
                                  : "border-status-critical/50 text-status-critical"
                              }`}
                            >
                              {item.verification.recovered ? "Verified Recovered" : "Verification Failed"}
                            </Badge>
                          ) : null}
                        </TableCell>

                        <TableCell className="min-w-[170px] space-y-2">
                          <Badge variant="secondary" className="font-mono text-[10px]">
                            {item.status}
                          </Badge>

                          {pendingApproval && item.plan ? (
                            <div className="space-y-1">
                              {item.plan.rationale ? (
                                <p className="text-[11px] text-muted-foreground">
                                  {item.plan.rationale}
                                </p>
                              ) : null}
                              <div className="flex flex-wrap gap-1.5">
                                <Button
                                  type="button"
                                  size="xs"
                                  disabled={approvalMutation.isPending || tickMutation.isPending}
                                  onClick={() =>
                                    void handleApproval(
                                      item.incident_id,
                                      item.plan!.id,
                                      "approve"
                                    )
                                  }
                                >
                                  <Check className="size-3" aria-hidden="true" />
                                  Approve
                                </Button>
                                <Button
                                  type="button"
                                  size="xs"
                                  variant="outline"
                                  disabled={approvalMutation.isPending || tickMutation.isPending}
                                  onClick={() =>
                                    void handleApproval(
                                      item.incident_id,
                                      item.plan!.id,
                                      "reject"
                                    )
                                  }
                                >
                                  <X className="size-3" aria-hidden="true" />
                                  Reject
                                </Button>
                              </div>
                            </div>
                          ) : null}
                        </TableCell>
                      </TableRow>
                    );
                  })}
                </TableBody>
              </Table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
