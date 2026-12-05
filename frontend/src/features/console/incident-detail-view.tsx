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
  const [commandSuccess, setCommandSuccess] = useState<{
    label: string;
    fields: Array<{ key: string; value: string }>;
  } | null>(null);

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
  const [verifyNote, setVerifyNote] = useState("Checked post-action telemetry recovery");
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
      const fields: Array<{ key: string; value: string }> = [];
      if (res && typeof res === "object") {
        const rec = res as Record<string, unknown>;
        const picks: Array<[string, unknown]> = [
          ["Incident", rec.id ?? rec.incident_id],
          ["Status", rec.status],
          ["Severity", rec.severity],
          ["Primary Service", rec.primary_service],
          ["Target", rec.cause_vs_symptom ?? rec.target],
          ["Plan ID", rec.plan_id ?? (rec.plan && typeof rec.plan === "object" ? (rec.plan as Record<string, unknown>).id : undefined)],
          ["Approval", rec.approval_state],
          ["Action ID", rec.action_id],
          ["Recovered", rec.recovered !== undefined ? String(rec.recovered) : undefined],
          ["Agent Run", rec.agent_run_id],
        ];
        for (const [k, v] of picks) {
          if (v !== undefined && v !== null && String(v).trim() !== "") {
            fields.push({ key: k, value: String(v) });
          }
        }
      }
      setCommandSuccess({ label: `${label} succeeded`, fields });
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
          <AlertTitle className="text-xs font-semibold">{commandSuccess.label}</AlertTitle>
          <AlertDescription className="mt-1.5 text-xs">
            {commandSuccess.fields.length > 0 ? (
              <div className="flex flex-wrap gap-2">
                {commandSuccess.fields.map((f) => (
                  <span
                    key={f.key}
                    className="inline-flex items-center gap-1 rounded border border-border/70 bg-background/80 px-2 py-0.5 font-mono text-[11px]"
                  >
                    <span className="text-muted-foreground">{f.key}:</span>
                    <span className="font-medium text-foreground">{f.value}</span>
                  </span>
                ))}
              </div>
            ) : (
              <span>Action recorded cleanly.</span>
            )}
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
          {(() => {
            const effectivePlanId = planIdInput.trim() || inc.plan?.id || "";
            const effectiveTarget =
              inc.plan?.target_id ??
              primaryCandidate?.target_id ??
              "DestinationRule/ledger-service";
            const isVerified = Boolean(
              inc.verification?.cause_removed && inc.verification?.symptom_resolved
            );

            const stageGuidance: Record<string, { badge: string; text: string }> = {
              DETECTED: {
                badge: "Step 1 · Investigate",
                text: "Run AI investigation or confirm a root cause in Attribution before planning a fix.",
              },
              ATTRIBUTING: {
                badge: "Step 1 · Investigating",
                text: "AI agent is correlating telemetry and change events.",
              },
              NEEDS_REVIEW: {
                badge: "Needs Operator Review",
                text: "Evidence is incomplete or declined. Confirm root cause in Attribution to proceed.",
              },
              ATTRIBUTED: {
                badge: "Step 2 · Create Plan",
                text: "Choose a remediation strategy below to generate a plan and evaluate safety guards.",
              },
              PLANNING: {
                badge: "Step 2 · Create Plan",
                text: "Choose a remediation strategy below to generate a plan and evaluate safety guards.",
              },
              AWAITING_APPROVAL: {
                badge: "Step 3 · Human Approval",
                text: `A safety guardrail or autonomy policy paused ${effectivePlanId || "this plan"}. Approve, reject, or escalate below.`,
              },
              EXECUTING: {
                badge: "Step 4 · Execute Fix",
                text: `Plan ${effectivePlanId || ""} is approved. Run the remediation action below.`,
              },
              VERIFYING: {
                badge: isVerified ? "Step 6 · Close Incident" : "Step 5 · Verify Recovery",
                text: isVerified
                  ? "Recovery verified. Enter error budget consumed and close the incident."
                  : "Action completed. Run Verification to confirm the fault cleared cleanly.",
              },
              RESOLVED: {
                badge: "Closed",
                text: "Incident is resolved. Reopen only if telemetry regresses.",
              },
              ESCALATED: {
                badge: "Escalated",
                text: "Blocked by safety/GitOps ownership or failed verification. Resume planning once resolved externally.",
              },
            };

            const guide = stageGuidance[inc.status] ?? {
              badge: inc.status,
              text: "Follow the next highlighted step below.",
            };

            return (
              <Card>
                <CardHeader className="pb-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <CardTitle className="flex items-center gap-2 text-sm">
                      <Play className="size-4 text-primary" aria-hidden="true" />
                      Remediation Workflow
                    </CardTitle>
                    <Badge variant="outline" className="font-mono text-[11px]">
                      {guide.badge}
                    </Badge>
                  </div>
                  <CardDescription className="text-xs">{guide.text}</CardDescription>
                </CardHeader>

                <CardContent className="space-y-4 text-xs">
                  {(inc.status === "DETECTED" ||
                    inc.status === "ATTRIBUTING" ||
                    inc.status === "NEEDS_REVIEW") && (
                    <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border bg-muted/20 p-3">
                      <div>
                        <p className="font-medium text-foreground">Run AI Investigation</p>
                        <p className="text-muted-foreground">
                          Inspects metrics, logs, traces, and config changes to propose a cause.
                        </p>
                      </div>
                      <Button
                        type="button"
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
                  )}

                  {(inc.status === "ATTRIBUTED" || inc.status === "PLANNING") && (
                    <div className="space-y-2 rounded-lg border border-primary/30 bg-primary/5 p-3">
                      <p className="font-medium text-foreground">
                        Step 2 — Select Mitigation for{" "}
                        <span className="font-mono">{effectiveTarget}</span>
                      </p>
                      <div className="flex flex-wrap items-center gap-2">
                        <Select
                          value={ladderLevel}
                          onValueChange={(v) => setLadderLevel(v ?? "roll_back")}
                        >
                          <SelectTrigger className="h-8 w-52 text-xs" aria-label="Mitigation strategy">
                            <SelectValue />
                          </SelectTrigger>
                          <SelectContent>
                            <SelectItem value="roll_back">Roll back change (GitOps PR)</SelectItem>
                            <SelectItem value="retry_with_backoff">Retry with backoff</SelectItem>
                            <SelectItem value="circuit_break">Circuit break</SelectItem>
                            <SelectItem value="fall_back">Fail back to safe route</SelectItem>
                            <SelectItem value="refresh">Refresh configuration</SelectItem>
                            <SelectItem value="quarantine">Quarantine instance</SelectItem>
                            <SelectItem value="escalate_to_human">Escalate to human</SelectItem>
                          </SelectContent>
                        </Select>
                        <Button
                          type="button"
                          size="sm"
                          disabled={planMutation.isPending}
                          onClick={() =>
                            void runCommand("Create remediation plan", () =>
                              planMutation.mutateAsync({
                                ladder_level: ladderLevel,
                                action: ladderLevel,
                                target: effectiveTarget,
                                actor,
                              })
                            )
                          }
                        >
                          Create Remediation Plan
                        </Button>
                      </div>
                    </div>
                  )}

                  {inc.status === "AWAITING_APPROVAL" && (
                    <div className="space-y-2.5 rounded-lg border border-status-review/40 bg-status-review/10 p-3">
                      <p className="font-medium text-foreground">
                        Step 3 — Human Approval Required for{" "}
                        <span className="font-mono">{effectivePlanId || "Plan"}</span>
                      </p>
                      <p className="text-muted-foreground">
                        Target: <span className="font-mono text-foreground">{effectiveTarget}</span> ·
                        Action:{" "}
                        <span className="font-mono text-foreground">
                          {inc.plan?.action_type ?? ladderLevel}
                        </span>
                      </p>
                      <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
                        <Input
                          value={approvalRationale}
                          onChange={(e) => setApprovalRationale(e.target.value)}
                          placeholder="Reason for approving or rejecting..."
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
                                  approvalId: effectivePlanId,
                                  decision: "approve",
                                  actor,
                                  rationale: approvalRationale || "Approved by operator",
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
                                  approvalId: effectivePlanId,
                                  decision: "reject",
                                  actor,
                                  rationale: approvalRationale || "Rejected by operator",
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
                                  approvalId: effectivePlanId,
                                  decision: "escalate",
                                  actor,
                                  rationale: approvalRationale || "Escalated by operator",
                                })
                              )
                            }
                          >
                            Escalate
                          </Button>
                        </div>
                      </div>
                    </div>
                  )}

                  {inc.status === "EXECUTING" && (
                    <div className="space-y-2 rounded-lg border border-primary/30 bg-primary/5 p-3">
                      <p className="font-medium text-foreground">
                        Step 4 — Execute Approved Mitigation ({inc.plan?.action_type ?? ladderLevel} →{" "}
                        <span className="font-mono">{effectiveTarget}</span>)
                      </p>
                      <div className="flex flex-wrap items-center gap-2">
                        <Button
                          type="button"
                          size="sm"
                          disabled={executeMutation.isPending}
                          onClick={() =>
                            void runCommand("Execute action", () =>
                              executeMutation.mutateAsync({
                                action: inc.plan?.action_type ?? ladderLevel,
                                target: effectiveTarget,
                                actor,
                                plan_id: effectivePlanId || undefined,
                                dry_run: false,
                                idempotency_key: lastIdempotencyKey,
                              })
                            )
                          }
                        >
                          Execute Action Now
                        </Button>
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          disabled={executeMutation.isPending}
                          onClick={() =>
                            void runCommand("Dry-run preview", () =>
                              executeMutation.mutateAsync({
                                action: inc.plan?.action_type ?? ladderLevel,
                                target: effectiveTarget,
                                actor,
                                plan_id: effectivePlanId || undefined,
                                dry_run: true,
                                idempotency_key: createIdempotencyKey(`dryrun:${id}`),
                              })
                            )
                          }
                        >
                          Preview Dry Run
                        </Button>
                      </div>
                    </div>
                  )}

                  {inc.status === "VERIFYING" && (
                    <div className="space-y-3 rounded-lg border border-border bg-muted/20 p-3">
                      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                        <div>
                          <p className="font-medium text-foreground">
                            Step 5a — Telemetry Recovery Check
                          </p>
                          <p className="text-muted-foreground">
                            Evaluates post-action metrics to confirm root cause removal &amp; SLO health.
                          </p>
                        </div>
                        <Button
                          type="button"
                          variant={isVerified ? "outline" : "default"}
                          size="sm"
                          disabled={verifyMutation.isPending}
                          onClick={() =>
                            void runCommand("Run verification", () =>
                              verifyMutation.mutateAsync({
                                actor,
                                note: verifyNote,
                              })
                            )
                          }
                        >
                          {isVerified ? "Re-check Verification" : "Verify Recovery"}
                        </Button>
                      </div>

                      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-3">
                        <div className="flex items-center gap-2">
                          <span className="text-muted-foreground">Error budget consumed:</span>
                          <Input
                            value={budgetConsumed}
                            onChange={(e) => setBudgetConsumed(e.target.value)}
                            placeholder="0.0164"
                            className="h-8 w-24 font-mono text-xs"
                            aria-label="Error budget consumed"
                          />
                        </div>
                        <Button
                          type="button"
                          size="sm"
                          variant={isVerified ? "default" : "secondary"}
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
                      </div>
                    </div>
                  )}

                  {inc.status === "RESOLVED" && (
                    <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-status-verified/40 bg-status-verified/10 p-3">
                      <span className="font-medium text-foreground">
                        This incident is resolved. Reopen only if symptoms return.
                      </span>
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        disabled={reopenMutation.isPending}
                        onClick={() =>
                          void runCommand("Reopen incident", () =>
                            reopenMutation.mutateAsync(actor)
                          )
                        }
                      >
                        Reopen Incident
                      </Button>
                    </div>
                  )}

                  {inc.status === "ESCALATED" && (
                    <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-status-critical/40 bg-status-critical/10 p-3">
                      <span className="font-medium text-foreground">
                        Escalated to human engineering. Resume after resolving external blockers.
                      </span>
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        disabled={resumeMutation.isPending}
                        onClick={() =>
                          void runCommand("Resume planning", () =>
                            resumeMutation.mutateAsync(actor)
                          )
                        }
                      >
                        Resume Planning
                      </Button>
                    </div>
                  )}

                  <details className="rounded-md border border-border px-3 py-2 text-xs">
                    <summary className="cursor-pointer font-medium text-muted-foreground hover:text-foreground">
                      Advanced &amp; Manual Overrides (Idempotency Key / Re-run Tools)
                    </summary>
                    <div className="mt-3 space-y-3 border-t border-border pt-3">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-muted-foreground">Plan ID:</span>
                        <Input
                          value={planIdInput}
                          onChange={(e) => setPlanIdInput(e.target.value)}
                          placeholder={inc.plan?.id ?? "PLAN-..."}
                          className="h-7 w-36 font-mono text-xs"
                          aria-label="Manual Plan ID override"
                        />
                        <Input
                          value={verifyNote}
                          onChange={(e) => setVerifyNote(e.target.value)}
                          placeholder="Verification note..."
                          className="h-7 w-56 text-xs"
                          aria-label="Verification note"
                        />
                      </div>
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono text-[11px] text-muted-foreground">
                          Idempotency Key: {lastIdempotencyKey}
                        </span>
                        <Button
                          type="button"
                          variant="ghost"
                          size="xs"
                          onClick={() => setLastIdempotencyKey(globalThis.crypto.randomUUID())}
                        >
                          <RotateCcw className="size-3" aria-hidden="true" />
                          New Key
                        </Button>
                        <Button
                          type="button"
                          variant="outline"
                          size="xs"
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
                          Re-run AI Agent
                        </Button>
                      </div>
                    </div>
                  </details>
                </CardContent>
              </Card>
            );
          })()}

          {inc.verification ? (
            <Card>
              <CardHeader className="pb-2">
                <div className="flex items-center justify-between gap-2">
                  <CardTitle className="flex items-center gap-2 text-sm">
                    <CheckCircle2 className="size-4 text-status-verified" aria-hidden="true" />
                    Independent Recovery Verification
                  </CardTitle>
                  <Badge
                    variant="outline"
                    className={`font-mono text-[10px] ${
                      inc.verification.cause_removed && inc.verification.symptom_resolved
                        ? "border-status-verified/50 text-status-verified"
                        : "border-status-critical/50 text-status-critical"
                    }`}
                  >
                    {inc.verification.cause_removed && inc.verification.symptom_resolved
                      ? "RECOVERED"
                      : "UNRESOLVED"}
                  </Badge>
                </div>
              </CardHeader>
              <CardContent className="space-y-1.5 text-xs">
                <p className="text-muted-foreground">{inc.verification.summary}</p>
                <div className="flex flex-wrap gap-3 font-mono text-[11px]">
                  <span>Cause removed: {String(inc.verification.cause_removed)}</span>
                  <span>Symptom resolved: {String(inc.verification.symptom_resolved)}</span>
                </div>
              </CardContent>
            </Card>
          ) : null}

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
