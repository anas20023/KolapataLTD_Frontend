"use client";

import { useState } from "react";
import Link from "next/link";
import {
  Activity,
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  Clock,
  Gauge,
  History,
  LayoutList,
  PauseCircle,
  Play,
  RotateCcw,
  Search,
  ShieldCheck,
  SkipForward,
  Wrench,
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
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { ErrorState, LoadingState } from "@/components/ui/state-blocks";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  useApprovalDecisionMutation,
  useClosureMutation,
  useExecuteActionMutation,
  useHistoryQuery,
  useIncidentAttributionMutation,
  useIncidentDetailQuery,
  useIncidentPlanMutation,
  usePatchIncidentMutation,
  useReopenIncidentMutation,
  useResumeIncidentMutation,
  useStartAgentRunMutation,
  useVerificationMutation,
} from "@/features/console/queries";
import { DataSourceBanner, SeverityBadge } from "@/features/shared/data-source-banner";
import { ApiError, createIdempotencyKey } from "@/lib/api";
import { useSession } from "@/lib/auth-client";
import { formatBstDateTime, formatPercent } from "@/lib/format";
import type { IncidentStageResult, Severity } from "@/types/api";

function stageIcon(status: IncidentStageResult["status"]) {
  if (status === "done") return <CheckCircle2 className="size-3.5 text-status-verified" aria-hidden="true" />;
  if (status === "active") return <Activity className="size-3.5 text-status-info" aria-hidden="true" />;
  if (status === "held") return <PauseCircle className="size-3.5 text-status-review" aria-hidden="true" />;
  if (status === "failed") return <AlertTriangle className="size-3.5 text-status-critical" aria-hidden="true" />;
  if (status === "skipped") return <SkipForward className="size-3.5 text-muted-foreground" aria-hidden="true" />;
  return <Clock className="size-3.5 text-muted-foreground" aria-hidden="true" />;
}

export function IncidentDetailView({ id }: { id: string }) {
  const { data: session } = useSession();
  const actor = session?.user?.email ?? "sre-demo";

  const detailQuery = useIncidentDetailQuery(id);
  const historyQuery = useHistoryQuery(id);

  const patchMutation = usePatchIncidentMutation(id);
  const attributionMutation = useIncidentAttributionMutation(id);
  const planMutation = useIncidentPlanMutation(id);
  const approvalMutation = useApprovalDecisionMutation();
  const executeMutation = useExecuteActionMutation(id);
  const verifyMutation = useVerificationMutation(id);
  const closureMutation = useClosureMutation(id);
  const reopenMutation = useReopenIncidentMutation(id);
  const resumeMutation = useResumeIncidentMutation(id);
  const startAgentMutation = useStartAgentRunMutation();

  const [commandError, setCommandError] = useState<string | null>(null);
  const [commandSuccess, setCommandSuccess] = useState<string | null>(null);

  // PATCH severity/review state
  const [nextSeverity, setNextSeverity] = useState<Severity>("SEV-1");
  const [severityReason, setSeverityReason] = useState<string>("");

  // Attribution correction state
  const [attrKind, setAttrKind] = useState("DestinationRule");
  const [attrName, setAttrName] = useState("ledger-service");
  const [attrField, setAttrField] = useState("trafficPolicy.connectionPool.tcp.maxConnections");
  const [attrPrev, setAttrPrev] = useState("200");
  const [attrCurr, setAttrCurr] = useState("20");
  const [attrCommit, setAttrCommit] = useState("a41f9c2");
  const [attrRationale, setAttrRationale] = useState("");

  // Plan, approval, execution, verification, closure state
  const [ladderLevel, setLadderLevel] = useState("roll_back");
  const [planIdInput, setPlanIdInput] = useState("");
  const [approvalRationale, setApprovalRationale] = useState("");
  const [verifyNote, setVerifyNote] = useState("Edge SLI recovered to 99.95%");
  const [budgetConsumed, setBudgetConsumed] = useState("0.0164");
  const [lastIdempotencyKey, setLastIdempotencyKey] = useState<string>(() =>
    createIdempotencyKey(`action:${id}`)
  );

  if (detailQuery.isLoading) {
    return <LoadingState label={`Loading incident ${id}...`} rows={6} />;
  }

  if (detailQuery.error || !detailQuery.data) {
    return (
      <ErrorState
        title={`Unable to load incident ${id}`}
        message={
          detailQuery.error instanceof Error
            ? detailQuery.error.message
            : "Incident not found."
        }
        onRetry={() => void detailQuery.refetch()}
      />
    );
  }

  const inc = detailQuery.data;
  const effectivePlanId = planIdInput.trim() || inc.plan?.id || "";
  const history = historyQuery.data?.items ?? [];
  const primaryCandidate = inc.attribution.candidates[0];

  async function runCommand(label: string, fn: () => Promise<unknown>) {
    setCommandError(null);
    setCommandSuccess(null);
    try {
      const res = await fn();
      if (res && typeof res === "object" && "plan_id" in res && typeof res.plan_id === "string") {
        setPlanIdInput(res.plan_id);
      }
      setCommandSuccess(`${label} succeeded${res ? `: ${JSON.stringify(res)}` : "."}`);
    } catch (err) {
      if (err instanceof ApiError) {
        setCommandError(
          `${err.status} ${err.code}: ${err.message}${err.detail ? ` — ${err.detail}` : ""}`
        );
      } else {
        setCommandError(err instanceof Error ? err.message : "Command failed.");
      }
    }
  }

  return (
    <div className="space-y-5">
      <div className="space-y-2">
        <Link
          href="/incidents"
          className="inline-flex items-center gap-1.5 text-xs text-muted-foreground hover:text-foreground"
        >
          <ArrowLeft className="size-3.5" aria-hidden="true" />
          Back to incidents
        </Link>

        <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="font-mono text-lg font-semibold">{inc.id}</h1>
              <SeverityBadge severity={inc.severity} />
              <Badge variant="secondary" className="font-mono text-[11px]">
                {inc.status}
              </Badge>
              <Badge variant="outline" className="font-mono text-[11px]">
                Review: {inc.review_status}
              </Badge>
              <Badge variant="outline" className="font-mono text-[11px]">
                Autonomy: {inc.autonomy}
              </Badge>
            </div>
            <p className="text-sm text-foreground">{inc.summary}</p>
            {inc.severity_reason ? (
              <p className="text-xs text-muted-foreground">{inc.severity_reason}</p>
            ) : null}
          </div>
          <div className="inline-flex items-center gap-1 font-mono text-xs text-muted-foreground tabular-nums">
            <Clock className="size-3" aria-hidden="true" />
            Updated {formatBstDateTime(inc.updated_at)}
          </div>
        </div>
      </div>

      <DataSourceBanner />

      {commandError ? (
        <Alert variant="destructive">
          <AlertTriangle className="size-4" aria-hidden="true" />
          <AlertTitle className="text-xs font-semibold">Command Rejected</AlertTitle>
          <AlertDescription className="text-xs">{commandError}</AlertDescription>
        </Alert>
      ) : null}

      {commandSuccess ? (
        <Alert className="border-status-verified/40 bg-status-verified/10">
          <CheckCircle2 className="size-4 text-status-verified" aria-hidden="true" />
          <AlertTitle className="text-xs font-semibold">Command Recorded</AlertTitle>
          <AlertDescription className="font-mono text-xs break-all">
            {commandSuccess}
          </AlertDescription>
        </Alert>
      ) : null}

      <Card>
        <CardHeader className="pb-2">
          <CardTitle className="text-sm">Investigation Pipeline</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="grid gap-2 sm:grid-cols-4 lg:grid-cols-8">
            {inc.stage_results.map((stage) => (
              <div
                key={stage.stage}
                className="rounded-md border border-border bg-muted/30 p-2.5"
              >
                <div className="flex items-center justify-between gap-1">
                  <span className="inline-flex items-center gap-1 text-xs font-medium">
                    {stageIcon(stage.status)}
                    {stage.stage}
                  </span>
                </div>
                <div className="mt-1 font-mono text-[10px] text-muted-foreground uppercase">
                  {stage.status}
                </div>
                {stage.note ? (
                  <p className="mt-1 text-[11px] text-muted-foreground">{stage.note}</p>
                ) : null}
              </div>
            ))}
          </div>
        </CardContent>
      </Card>

      <Tabs defaultValue="overview" className="space-y-4">
        <TabsList>
          <TabsTrigger value="overview" className="gap-1.5 text-xs">
            <LayoutList className="size-3.5" aria-hidden="true" />
            Overview &amp; SLO
          </TabsTrigger>
          <TabsTrigger value="attribution" className="gap-1.5 text-xs">
            <Search className="size-3.5" aria-hidden="true" />
            Attribution
          </TabsTrigger>
          <TabsTrigger value="plan" className="gap-1.5 text-xs">
            <Wrench className="size-3.5" aria-hidden="true" />
            Plan &amp; Actions
          </TabsTrigger>
          <TabsTrigger value="history" className="gap-1.5 text-xs">
            <History className="size-3.5" aria-hidden="true" />
            History ({history.length})
          </TabsTrigger>
        </TabsList>

        <TabsContent value="overview" className="space-y-4">
          <div className="grid gap-4 md:grid-cols-2">
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-sm">
                  <Activity className="size-4 text-primary" aria-hidden="true" />
                  Impact &amp; Blast Radius
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-2 text-xs">
                <div className="flex justify-between">
                  <span className="text-muted-foreground">Blast Radius</span>
                  <span className="font-mono">
                    {inc.blast_radius.length > 0 ? inc.blast_radius.join(", ") : "—"}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-muted-foreground">Edge Error Rate</span>
                  <span className="font-mono tabular-nums">
                    {formatPercent(inc.impact.edge_error_rate, 2)}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-muted-foreground">Internal Error Rate</span>
                  <span className="font-mono tabular-nums">
                    {formatPercent(inc.impact.internal_error_rate, 2)}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-muted-foreground">Load Amplification</span>
                  <span className="font-mono tabular-nums">
                    {inc.impact.load_amplification ? `${inc.impact.load_amplification}x` : "—"}
                  </span>
                </div>
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-sm">
                  <Gauge className="size-4 text-primary" aria-hidden="true" />
                  SLO &amp; Error Budget
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-2 text-xs">
                <div className="flex justify-between">
                  <span className="text-muted-foreground">Budget Consumed / Remaining</span>
                  <span className="font-mono tabular-nums">
                    {formatPercent(inc.error_budget_consumed, 2)} /{" "}
                    {formatPercent(inc.error_budget_remaining, 2)}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-muted-foreground">Raw / Corrected SLI</span>
                  <span className="font-mono tabular-nums">
                    {formatPercent(inc.slo.raw_sli, 2)} / {formatPercent(inc.slo.corrected_sli, 2)}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-muted-foreground">Numerator / Denominator</span>
                  <span className="font-mono tabular-nums">
                    {inc.slo.numerator_good !== null ? inc.slo.numerator_good.toLocaleString() : "—"}{" "}
                    /{" "}
                    {inc.slo.denominator_total !== null
                      ? inc.slo.denominator_total.toLocaleString()
                      : "—"}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-muted-foreground">Excluded Canary / Shed</span>
                  <span className="font-mono tabular-nums">
                    {inc.slo.excluded_canary ?? "—"} / {inc.slo.excluded_shed ?? "—"}
                  </span>
                </div>
              </CardContent>
            </Card>
          </div>

          <Card>
            <CardHeader>
              <CardTitle className="text-sm">
                Update Severity / Request Review (PATCH /incidents/{inc.id})
              </CardTitle>
            </CardHeader>
            <CardContent className="flex flex-col gap-2 sm:flex-row sm:items-center">
              <Select
                value={nextSeverity}
                onValueChange={(v) => setNextSeverity((v as Severity) ?? "SEV-1")}
              >
                <SelectTrigger className="h-8 w-40 text-xs" aria-label="Select severity">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="SEV-1">SEV-1</SelectItem>
                  <SelectItem value="SEV-2">SEV-2</SelectItem>
                  <SelectItem value="SEV-3">SEV-3</SelectItem>
                  <SelectItem value="UNATTRIBUTED">UNATTRIBUTED</SelectItem>
                </SelectContent>
              </Select>
              <Input
                value={severityReason}
                onChange={(e) => setSeverityReason(e.target.value)}
                placeholder="Severity change rationale..."
                className="h-8 text-xs"
                aria-label="Severity reason"
              />
              <Button
                type="button"
                size="sm"
                variant="outline"
                disabled={patchMutation.isPending}
                onClick={() =>
                  void runCommand("Update severity", () =>
                    patchMutation.mutateAsync({
                      severity: nextSeverity,
                      severity_reason: severityReason || `Set to ${nextSeverity} by ${actor}`,
                      actor,
                    })
                  )
                }
              >
                Apply Severity
              </Button>
              <Button
                type="button"
                size="sm"
                variant="secondary"
                disabled={patchMutation.isPending}
                onClick={() =>
                  void runCommand("Request manual review", () =>
                    patchMutation.mutateAsync({
                      request_review: true,
                      actor,
                    })
                  )
                }
              >
                Request Review
              </Button>
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="attribution" className="space-y-4">
          {inc.attribution.candidates.map((c) => (
            <Card key={c.id}>
              <CardHeader>
                <div className="flex items-center justify-between">
                  <CardTitle className="font-mono text-sm">
                    {c.object_kind}/{c.object_name}
                  </CardTitle>
                  <Badge variant="outline" className="font-mono text-[10px]">
                    Confidence: {c.confidence_band}
                  </Badge>
                </div>
                <CardDescription className="text-xs">{c.summary}</CardDescription>
              </CardHeader>
              <CardContent className="space-y-3 text-xs">
                <div>
                  <span className="text-muted-foreground">Field: </span>
                  <code className="font-mono">{c.field}</code> ({c.previous_value} →{" "}
                  {c.current_value})
                </div>
                <div>
                  <span className="text-muted-foreground">Mechanism: </span>
                  {c.mechanism}
                </div>
                {c.support_ids.length > 0 ? (
                  <div>
                    <span className="text-muted-foreground">Supporting IDs: </span>
                    <span className="font-mono">{c.support_ids.join(", ")}</span>
                  </div>
                ) : null}
                {c.ruled_out.length > 0 ? (
                  <div>
                    <span className="text-muted-foreground">Ruled out: </span>
                    <ul className="mt-1 list-disc pl-5 text-muted-foreground">
                      {c.ruled_out.map((item) => (
                        <li key={item}>{item}</li>
                      ))}
                    </ul>
                  </div>
                ) : null}
                <div className="flex flex-wrap gap-2 border-t border-border pt-3">
                  <Button
                    type="button"
                    size="sm"
                    disabled={attributionMutation.isPending}
                    onClick={() =>
                      void runCommand("Confirm attribution", () =>
                        attributionMutation.mutateAsync({
                          decision: "confirm",
                          object_kind: c.object_kind,
                          object_name: c.object_name,
                          field: c.field ?? undefined,
                          previous_value: c.previous_value ?? undefined,
                          current_value: c.current_value ?? undefined,
                          change_event: c.change_id ?? undefined,
                          ruled_out: c.ruled_out,
                          actor,
                        })
                      )
                    }
                  >
                    Confirm Attribution
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={attributionMutation.isPending}
                    onClick={() =>
                      void runCommand("Decline attribution", () =>
                        attributionMutation.mutateAsync({
                          decision: "decline",
                          actor,
                          rationale: attrRationale || "Operator requested further review",
                        })
                      )
                    }
                  >
                    Decline &amp; Request Review
                  </Button>
                </div>
              </CardContent>
            </Card>
          ))}

          <Card>
            <CardHeader>
              <CardTitle className="text-sm">
                Correct Attribution (POST /incidents/{inc.id}/attribution)
              </CardTitle>
              <CardDescription className="text-xs">
                Override or supply exact object, field, diff values, and commit SHA
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-3 text-xs">
              <div className="grid gap-2 sm:grid-cols-3">
                <Input
                  value={attrKind}
                  onChange={(e) => setAttrKind(e.target.value)}
                  placeholder="object_kind"
                  className="h-8 font-mono text-xs"
                  aria-label="Object kind"
                />
                <Input
                  value={attrName}
                  onChange={(e) => setAttrName(e.target.value)}
                  placeholder="object_name"
                  className="h-8 font-mono text-xs"
                  aria-label="Object name"
                />
                <Input
                  value={attrCommit}
                  onChange={(e) => setAttrCommit(e.target.value)}
                  placeholder="change_event"
                  className="h-8 font-mono text-xs"
                  aria-label="Change event"
                />
              </div>
              <div className="grid gap-2 sm:grid-cols-3">
                <Input
                  value={attrField}
                  onChange={(e) => setAttrField(e.target.value)}
                  placeholder="field"
                  className="h-8 font-mono text-xs"
                  aria-label="Field path"
                />
                <Input
                  value={attrPrev}
                  onChange={(e) => setAttrPrev(e.target.value)}
                  placeholder="previous_value"
                  className="h-8 font-mono text-xs"
                  aria-label="Previous value"
                />
                <Input
                  value={attrCurr}
                  onChange={(e) => setAttrCurr(e.target.value)}
                  placeholder="current_value"
                  className="h-8 font-mono text-xs"
                  aria-label="Current value"
                />
              </div>
              <div className="flex flex-col gap-2 sm:flex-row">
                <Input
                  value={attrRationale}
                  onChange={(e) => setAttrRationale(e.target.value)}
                  placeholder="Correction rationale..."
                  className="h-8 text-xs"
                  aria-label="Attribution correction rationale"
                />
                <Button
                  type="button"
                  size="sm"
                  disabled={attributionMutation.isPending}
                  onClick={() =>
                    void runCommand("Correct attribution", () =>
                      attributionMutation.mutateAsync({
                        decision: "correct",
                        object_kind: attrKind,
                        object_name: attrName,
                        field: attrField,
                        previous_value: attrPrev,
                        current_value: attrCurr,
                        change_event: attrCommit,
                        actor,
                        rationale: attrRationale,
                      })
                    )
                  }
                >
                  Submit Correction
                </Button>
              </div>
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="plan" className="space-y-4">
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-sm">
                <Play className="size-4 text-primary" aria-hidden="true" />
                Incident Lifecycle Controls (Postman /api/v1)
              </CardTitle>
              <CardDescription className="text-xs">
                Plan → Approve/Reject/Escalate → Idempotent Execute/Replay → Verify → Close
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4 text-xs">
              <div className="flex flex-wrap items-center gap-2">
                <Select value={ladderLevel} onValueChange={(v) => setLadderLevel(v ?? "roll_back")}>
                  <SelectTrigger className="h-8 w-44 text-xs" aria-label="Ladder level">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="retry_backoff">retry_backoff</SelectItem>
                    <SelectItem value="refresh">refresh</SelectItem>
                    <SelectItem value="circuit_break">circuit_break</SelectItem>
                    <SelectItem value="fallback">fallback</SelectItem>
                    <SelectItem value="roll_back">roll_back</SelectItem>
                    <SelectItem value="quarantine">quarantine</SelectItem>
                    <SelectItem value="escalate">escalate</SelectItem>
                  </SelectContent>
                </Select>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={planMutation.isPending}
                  onClick={() =>
                    void runCommand("Propose plan", () =>
                      planMutation.mutateAsync({
                        ladder_level: ladderLevel,
                        action: ladderLevel,
                        target:
                          primaryCandidate?.target_id ?? "DestinationRule/ledger-service",
                        actor,
                      })
                    )
                  }
                >
                  Propose Plan
                </Button>
              </div>

              <div className="flex flex-col gap-2 border-t border-border pt-3 sm:flex-row sm:items-center">
                <Input
                  value={effectivePlanId}
                  onChange={(e) => setPlanIdInput(e.target.value)}
                  placeholder={inc.plan?.id || "Propose a plan first"}
                  className="h-8 w-36 font-mono text-xs"
                  aria-label="Plan ID"
                />
                <Input
                  value={approvalRationale}
                  onChange={(e) => setApprovalRationale(e.target.value)}
                  placeholder="Approval / rejection rationale..."
                  className="h-8 text-xs"
                  aria-label="Approval rationale"
                />
                <div className="flex shrink-0 flex-wrap gap-2">
                  <Button
                    type="button"
                    size="sm"
                    disabled={approvalMutation.isPending || !effectivePlanId}
                    onClick={() =>
                      void runCommand("Approve plan", () =>
                        approvalMutation.mutateAsync({
                          incidentId: inc.id,
                          planId: effectivePlanId,
                          decision: "approve",
                          actor,
                          rationale: approvalRationale || "Approved in console",
                        })
                      )
                    }
                  >
                    Approve
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    disabled={approvalMutation.isPending || !effectivePlanId}
                    onClick={() =>
                      void runCommand("Reject plan", () =>
                        approvalMutation.mutateAsync({
                          incidentId: inc.id,
                          planId: effectivePlanId,
                          decision: "reject",
                          actor,
                          rationale: approvalRationale || "Rejected in console",
                        })
                      )
                    }
                  >
                    Reject
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    variant="destructive"
                    disabled={approvalMutation.isPending || !effectivePlanId}
                    onClick={() =>
                      void runCommand("Escalate plan", () =>
                        approvalMutation.mutateAsync({
                          incidentId: inc.id,
                          planId: effectivePlanId,
                          decision: "escalate",
                          actor,
                          rationale: approvalRationale || "Escalated in console",
                        })
                      )
                    }
                  >
                    Escalate
                  </Button>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2 border-t border-border pt-3">
                <span className="font-mono text-[11px] text-muted-foreground">
                  Key: {lastIdempotencyKey}
                </span>
                <Button
                  type="button"
                  size="sm"
                  disabled={executeMutation.isPending}
                  onClick={() =>
                    void runCommand("Execute action", () =>
                      executeMutation.mutateAsync({
                        action: inc.plan?.action_type ?? ladderLevel,
                        target:
                          inc.plan?.target_id ??
                          primaryCandidate?.target_id ??
                          "DestinationRule/ledger-service",
                        actor,
                        plan_id: inc.plan?.id ?? planIdInput,
                        dry_run: false,
                        idempotency_key: lastIdempotencyKey,
                      })
                    )
                  }
                >
                  Execute / Replay Action
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={executeMutation.isPending}
                  onClick={() =>
                    void runCommand("Dry-run action", () =>
                      executeMutation.mutateAsync({
                        action: inc.plan?.action_type ?? ladderLevel,
                        target:
                          inc.plan?.target_id ??
                          primaryCandidate?.target_id ??
                          "DestinationRule/ledger-service",
                        actor,
                        plan_id: inc.plan?.id ?? planIdInput,
                        dry_run: true,
                        idempotency_key: createIdempotencyKey(`dryrun:${id}`),
                      })
                    )
                  }
                >
                  Dry Run
                </Button>
                <Button
                  type="button"
                  variant="ghost"
                  size="xs"
                  onClick={() => setLastIdempotencyKey(globalThis.crypto.randomUUID())}
                >
                  <RotateCcw className="size-3" aria-hidden="true" />
                  New Key
                </Button>
              </div>

              <div className="flex flex-col gap-2 border-t border-border pt-3 sm:flex-row sm:items-center">
                <Input
                  value={verifyNote}
                  onChange={(e) => setVerifyNote(e.target.value)}
                  placeholder="Verification note..."
                  className="h-8 text-xs"
                  aria-label="Verification note"
                />
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={verifyMutation.isPending}
                  onClick={() =>
                    void runCommand("Evaluate verification", () =>
                      verifyMutation.mutateAsync({
                        actor,
                        note: verifyNote,
                      })
                    )
                  }
                >
                  Run Verification
                </Button>
              </div>

              <div className="flex flex-wrap items-center gap-2 border-t border-border pt-3">
                <Input
                  value={budgetConsumed}
                  onChange={(e) => setBudgetConsumed(e.target.value)}
                  placeholder="budget_consumed"
                  className="h-8 w-32 font-mono text-xs"
                  aria-label="Budget consumed"
                />
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  disabled={closureMutation.isPending}
                  onClick={() =>
                    void runCommand("Close incident", () =>
                      closureMutation.mutateAsync({
                        actor,
                        budget_consumed: Number(budgetConsumed) || inc.error_budget_consumed,
                      })
                    )
                  }
                >
                  Close Incident
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={reopenMutation.isPending || inc.status !== "RESOLVED"}
                  onClick={() =>
                    void runCommand("Reopen incident", () =>
                      reopenMutation.mutateAsync(actor)
                    )
                  }
                >
                  Reopen
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={resumeMutation.isPending}
                  onClick={() =>
                    void runCommand("Resume incident", () =>
                      resumeMutation.mutateAsync(actor)
                    )
                  }
                >
                  Resume
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={startAgentMutation.isPending}
                  onClick={() =>
                    void runCommand("Start AI investigation", () =>
                      startAgentMutation.mutateAsync({
                        incident_id: id,
                        adapter: "llm",
                      })
                    )
                  }
                >
                  Run AI Agent
                </Button>
              </div>
            </CardContent>
          </Card>

          {inc.plan ? (
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2 font-mono text-sm">
                  <ShieldCheck className="size-4 text-primary" aria-hidden="true" />
                  {inc.plan.id} ({inc.plan.action_type} → {inc.plan.target_id})
                </CardTitle>
                <CardDescription className="text-xs">
                  Ladder: {inc.plan.ladder_level} · {inc.plan.reversibility} ·{" "}
                  {inc.plan.idempotency_class}
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-2 text-xs">
                {inc.plan.guard_outcomes.map((g) => (
                  <div
                    key={g.guard}
                    className="flex flex-col justify-between gap-1 rounded-md border border-border p-2.5 sm:flex-row sm:items-center"
                  >
                    <div>
                      <span className="font-mono font-medium">{g.guard}</span>
                      <p className="text-muted-foreground">{g.reason}</p>
                    </div>
                    <Badge variant="outline" className="w-fit font-mono text-[10px]">
                      {g.status.toUpperCase()}
                    </Badge>
                  </div>
                ))}
              </CardContent>
            </Card>
          ) : null}

          {inc.actions.map((act) => (
            <Card key={act.id}>
              <CardHeader className="pb-2">
                <div className="flex items-center justify-between">
                  <CardTitle className="font-mono text-sm">
                    {act.id} · {act.action_type}
                  </CardTitle>
                  <Badge variant="outline" className="font-mono text-[10px]">
                    {act.status.toUpperCase()}
                  </Badge>
                </div>
                <CardDescription className="font-mono text-[11px]">
                  Key: {act.idempotency_key} · {formatBstDateTime(act.executed_at)}
                </CardDescription>
              </CardHeader>
              {act.reason ? (
                <CardContent className="text-xs text-muted-foreground">{act.reason}</CardContent>
              ) : null}
            </Card>
          ))}
        </TabsContent>

        <TabsContent value="history" className="space-y-2">
          {history.map((evt) => (
            <Card key={evt.id}>
              <CardContent className="flex flex-col gap-1 p-4 text-xs">
                <div className="flex items-center justify-between">
                  <span className="font-mono font-medium">{evt.event_type}</span>
                  <span className="font-mono text-muted-foreground tabular-nums">
                    {formatBstDateTime(evt.timestamp)}
                  </span>
                </div>
                <p className="text-muted-foreground">{evt.summary}</p>
                <span className="font-mono text-[11px] text-muted-foreground">
                  Actor: {evt.actor}
                  {evt.evidence_ids.length > 0
                    ? ` · Evidence: ${evt.evidence_ids.join(", ")}`
                    : ""}
                </span>
              </CardContent>
            </Card>
          ))}
        </TabsContent>
      </Tabs>
    </div>
  );
}
