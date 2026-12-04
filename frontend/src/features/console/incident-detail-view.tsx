"use client";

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
  Search,
  ShieldCheck,
  SkipForward,
  Wrench,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { ErrorState, LoadingState } from "@/components/ui/state-blocks";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useHistoryQuery, useIncidentDetailQuery } from "@/features/console/queries";
import { DataSourceBanner, SeverityBadge } from "@/features/shared/data-source-banner";
import { formatBstDateTime, formatPercent } from "@/lib/format";
import type { IncidentStageResult } from "@/types/api";

function stageIcon(status: IncidentStageResult["status"]) {
  if (status === "done") return <CheckCircle2 className="size-3.5 text-status-verified" aria-hidden="true" />;
  if (status === "active") return <Activity className="size-3.5 text-status-info" aria-hidden="true" />;
  if (status === "held") return <PauseCircle className="size-3.5 text-status-review" aria-hidden="true" />;
  if (status === "failed") return <AlertTriangle className="size-3.5 text-status-critical" aria-hidden="true" />;
  if (status === "skipped") return <SkipForward className="size-3.5 text-muted-foreground" aria-hidden="true" />;
  return <Clock className="size-3.5 text-muted-foreground" aria-hidden="true" />;
}

export function IncidentDetailView({ id }: { id: string }) {
  const detailQuery = useIncidentDetailQuery(id);
  const historyQuery = useHistoryQuery(id);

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
            <p className="text-xs text-muted-foreground">{inc.severity_reason}</p>
          </div>
          <div className="inline-flex items-center gap-1 font-mono text-xs text-muted-foreground tabular-nums">
            <Clock className="size-3" aria-hidden="true" />
            Updated {formatBstDateTime(inc.updated_at)}
          </div>
        </div>
      </div>

      <DataSourceBanner />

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

        <TabsContent value="overview" className="grid gap-4 md:grid-cols-2">
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-sm">
                <Activity className="size-4 text-primary" aria-hidden="true" />
                Impact &amp; Retry Amplification
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-2 text-xs">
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
                <span className="text-muted-foreground">Attempts / Failed Request</span>
                <span className="font-mono tabular-nums">
                  {inc.impact.attempts_per_failed_request ?? "—"}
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
                SLO &amp; Exclusions
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-2 text-xs">
              <div className="flex justify-between">
                <span className="text-muted-foreground">Raw SLI</span>
                <span className="font-mono tabular-nums">
                  {formatPercent(inc.slo.raw_sli, 2)}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-muted-foreground">Corrected SLI</span>
                <span className="font-mono tabular-nums">
                  {formatPercent(inc.slo.corrected_sli, 2)}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-muted-foreground">Numerator / Denominator</span>
                <span className="font-mono tabular-nums">
                  {inc.slo.numerator_good.toLocaleString()} /{" "}
                  {inc.slo.denominator_total.toLocaleString()}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-muted-foreground">Excluded Canary / Shed</span>
                <span className="font-mono tabular-nums">
                  {inc.slo.excluded_canary} / {inc.slo.excluded_shed}
                </span>
              </div>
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
              <CardContent className="space-y-2 text-xs">
                <div>
                  <span className="text-muted-foreground">Field: </span>
                  <code className="font-mono">{c.field}</code> ({c.previous_value} →{" "}
                  {c.current_value})
                </div>
                <div>
                  <span className="text-muted-foreground">Mechanism: </span>
                  {c.mechanism}
                </div>
                <div>
                  <span className="text-muted-foreground">Supporting IDs: </span>
                  <span className="font-mono">{c.support_ids.join(", ")}</span>
                </div>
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
              </CardContent>
            </Card>
          ))}
        </TabsContent>

        <TabsContent value="plan" className="space-y-4">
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
                  Actor: {evt.actor} · Evidence: {evt.evidence_ids.join(", ")}
                </span>
              </CardContent>
            </Card>
          ))}
        </TabsContent>
      </Tabs>
    </div>
  );
}
