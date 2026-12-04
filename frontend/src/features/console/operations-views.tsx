"use client";

import { useState } from "react";
import {
  Activity,
  AlertTriangle,
  Check,
  CheckCircle2,
  Clock,
  Copy,
  Cpu,
  Database,
  FileText,
  Flag,
  GitCommitHorizontal,
  GitPullRequest,
  Globe,
  Layers,
  ShieldAlert,
  Waypoints,
} from "lucide-react";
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
import { GitHubDiffView } from "@/features/console/github-diff";
import {
  useObservationsQuery,
  useRevisionsQuery,
  useServicesQuery,
  useSloQuery,
} from "@/features/console/queries";
import { DataSourceBanner } from "@/features/shared/data-source-banner";
import { formatBstDateTime, formatPercent } from "@/lib/format";
import type { ObservationDto, RevisionDto } from "@/types/api";

function TierBadge({ tier }: { tier: "edge" | "core" | "off-edge" }) {
  const Icon = tier === "edge" ? Globe : tier === "core" ? Cpu : Database;
  return (
    <Badge variant="outline" className="gap-1 font-mono text-[10px]">
      <Icon className="size-3" aria-hidden="true" />
      {tier}
    </Badge>
  );
}

export function ServicesSloView() {
  const servicesQuery = useServicesQuery();
  const sloQuery = useSloQuery();

  if (servicesQuery.isLoading || sloQuery.isLoading) {
    return <LoadingState label="Loading services and SLO windows..." rows={5} />;
  }

  const services = servicesQuery.data?.items ?? [];
  const slos = sloQuery.data?.items ?? [];
  const error = servicesQuery.error || sloQuery.error;

  return (
    <div className="space-y-5">
      <div>
        <h1 className="flex items-center gap-2 text-lg font-semibold tracking-tight">
          <Activity className="size-4 text-primary" aria-hidden="true" />
          Services &amp; SLO
        </h1>
        <p className="text-xs text-muted-foreground">
          Service directory, paired-window burn thresholds, and exclusion counterfactuals
        </p>
      </div>

      <DataSourceBanner error={error} hasStaleData={services.length > 0} />

      {error && services.length === 0 ? (
        <ErrorState
          title="Unable to load services"
          message={error instanceof Error ? error.message : "Backend unavailable"}
          onRetry={() => {
            void servicesQuery.refetch();
            void sloQuery.refetch();
          }}
        />
      ) : null}

      <div className="grid gap-4 lg:grid-cols-2">
        {slos.map((slo) => (
          <Card key={slo.service_id}>
            <CardHeader>
              <div className="flex items-center justify-between gap-2">
                <CardTitle className="flex items-center gap-2 font-mono text-sm">
                  <Layers className="size-3.5 text-primary" aria-hidden="true" />
                  {slo.service_id}
                </CardTitle>
                <Badge variant="outline" className="font-mono text-[11px] tabular-nums">
                  Budget left:{" "}
                  {slo.remaining_budget_pct !== null
                    ? `${slo.remaining_budget_pct.toFixed(1)}%`
                    : "—"}
                </Badge>
              </div>
              <CardDescription className="text-xs">
                Raw SLI {formatPercent(slo.raw_sli, 2)} · Corrected SLI{" "}
                {formatPercent(slo.corrected_sli, 2)} (
                {slo.numerator_good !== null ? slo.numerator_good.toLocaleString() : "—"}/
                {slo.denominator_total !== null ? slo.denominator_total.toLocaleString() : "—"})
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-3 text-xs">
              <div className="space-y-1">
                <Progress value={slo.remaining_budget_pct ?? 0} className="h-1.5" />
              </div>

              <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                {slo.windows.map((w) => {
                  const burning = w.burn_rate !== null && w.burn_rate >= w.threshold * 0.75;
                  return (
                    <div key={w.window} className="rounded-md border border-border bg-muted/20 p-2">
                      <div className="flex items-center justify-between font-mono text-[11px] text-muted-foreground">
                        <span>{w.window}</span>
                        {burning ? (
                          <AlertTriangle className="size-3 text-status-review" aria-hidden="true" />
                        ) : (
                          <CheckCircle2 className="size-3 text-status-verified" aria-hidden="true" />
                        )}
                      </div>
                      <div className="mt-0.5 font-mono text-sm font-medium tabular-nums">
                        {w.burn_rate !== null ? `${w.burn_rate}x` : "—"}
                      </div>
                      <div className="text-[10px] text-muted-foreground">
                        Limit {w.threshold}x {!w.sufficient_data ? "· gap" : ""}
                      </div>
                    </div>
                  );
                })}
              </div>

              {slo.exclusions.length > 0 ? (
                <div className="space-y-1.5 border-t border-border pt-2.5">
                  <div className="font-medium text-foreground">
                    Exclusions &amp; Counterfactuals
                  </div>
                  {slo.exclusions.map((ex) => (
                    <div
                      key={ex.kind}
                      className="flex items-center justify-between gap-2 rounded border border-border/60 bg-muted/20 px-2.5 py-1.5 text-muted-foreground"
                    >
                      <span>{ex.kind}</span>
                      <span className="font-mono text-foreground tabular-nums">
                        {ex.count !== null ? ex.count.toLocaleString() : "—"} (without:{" "}
                        {formatPercent(ex.counterfactual_sli, 2)})
                      </span>
                    </div>
                  ))}
                </div>
              ) : null}
            </CardContent>
          </Card>
        ))}
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Service Directory</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Service</TableHead>
                  <TableHead>Owner</TableHead>
                  <TableHead>Tier</TableHead>
                  <TableHead className="text-right">Replicas</TableHead>
                  <TableHead className="text-right">RPS</TableHead>
                  <TableHead className="text-right">Edge Err</TableHead>
                  <TableHead className="text-right">Internal Err</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {services.map((s) => (
                  <TableRow key={s.id}>
                    <TableCell className="font-mono text-xs font-medium">{s.name}</TableCell>
                    <TableCell className="text-xs text-muted-foreground">{s.owner}</TableCell>
                    <TableCell>
                      <TierBadge tier={s.tier} />
                    </TableCell>
                    <TableCell className="text-right font-mono text-xs tabular-nums">
                      {s.replicas_ready !== null && s.replicas_desired !== null
                        ? `${s.replicas_ready}/${s.replicas_desired}`
                        : "—"}
                    </TableCell>
                    <TableCell className="text-right font-mono text-xs tabular-nums">
                      {s.request_rate_rps ?? "—"}
                    </TableCell>
                    <TableCell className="text-right font-mono text-xs tabular-nums">
                      {s.edge_member ? formatPercent(s.user_visible_error_rate, 2) : "N/A"}
                    </TableCell>
                    <TableCell className="text-right font-mono text-xs tabular-nums">
                      {formatPercent(s.internal_error_rate, 2)}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}

function ObservationKindMeta(kind: ObservationDto["kind"]) {
  if (kind === "metric") {
    return {
      Icon: Activity,
      queryLabel: "PromQL Query",
      badgeClass: "border-status-info/50 bg-status-info/10 text-status-info",
    };
  }
  if (kind === "log") {
    return {
      Icon: FileText,
      queryLabel: "LogQL Filter",
      badgeClass: "border-status-review/50 bg-status-review/10 text-status-review",
    };
  }
  return {
    Icon: Waypoints,
    queryLabel: "Trace Span Filter",
    badgeClass: "border-status-verified/50 bg-status-verified/10 text-status-verified",
  };
}

function CopyQueryButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);

  async function handleCopy() {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      // Clipboard unavailable in restricted contexts.
    }
  }

  return (
    <Button
      type="button"
      variant="ghost"
      size="xs"
      onClick={() => void handleCopy()}
      className="gap-1 text-[11px] text-muted-foreground hover:text-foreground"
    >
      {copied ? (
        <>
          <Check className="size-3 text-status-verified" aria-hidden="true" />
          Copied
        </>
      ) : (
        <>
          <Copy className="size-3" aria-hidden="true" />
          Copy query
        </>
      )}
    </Button>
  );
}

function formatAttributeHighlight(key: string, value: string | number | boolean): string {
  if (key === "response_flags" && (value === "UO" || value === "RL")) {
    return "border-status-critical/50 bg-status-critical/10 text-status-critical";
  }
  if (key === "response_code" && Number(value) >= 500) {
    return "border-status-critical/50 bg-status-critical/10 text-status-critical";
  }
  if (key === "orphan_client_span" && value === true) {
    return "border-status-review/50 bg-status-review/10 text-status-review";
  }
  return "border-border bg-muted/30 text-foreground";
}

export function EvidenceView() {
  const [kind, setKind] = useState<string>("ALL");
  const [service, setService] = useState<string>("ALL");
  const [limit, setLimit] = useState<number>(20);
  const obsQuery = useObservationsQuery({
    kind: kind === "ALL" ? undefined : kind,
    service: service === "ALL" ? undefined : service,
    limit,
  });

  if (obsQuery.isLoading) {
    return <LoadingState label="Loading observations..." rows={4} />;
  }

  const items = obsQuery.data?.items ?? [];
  const pagination = obsQuery.data?.pagination;

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="flex items-center gap-2 text-lg font-semibold tracking-tight">
            <FileText className="size-4 text-primary" aria-hidden="true" />
            Evidence Explorer
          </h1>
          <p className="text-xs text-muted-foreground">
            Readable metrics, logs, and trace spans indexed by stable observation ID
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Select value={kind} onValueChange={(v) => setKind(v ?? "ALL")}>
            <SelectTrigger className="h-8 w-36 text-xs" aria-label="Filter evidence kind">
              <SelectValue placeholder="Kind" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="ALL">All signals</SelectItem>
              <SelectItem value="metric">Metrics</SelectItem>
              <SelectItem value="log">Logs</SelectItem>
              <SelectItem value="span">Spans</SelectItem>
            </SelectContent>
          </Select>

          <Select value={service} onValueChange={(v) => setService(v ?? "ALL")}>
            <SelectTrigger className="h-8 w-40 text-xs" aria-label="Filter evidence service">
              <SelectValue placeholder="Service" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="ALL">All services</SelectItem>
              <SelectItem value="gateway-edge">gateway-edge</SelectItem>
              <SelectItem value="payments-api">payments-api</SelectItem>
              <SelectItem value="ledger-service">ledger-service</SelectItem>
              <SelectItem value="kyc-service">kyc-service</SelectItem>
              <SelectItem value="fx-rates-service">fx-rates-service</SelectItem>
            </SelectContent>
          </Select>

          <Select value={String(limit)} onValueChange={(v) => setLimit(Number(v ?? 50))}>
            <SelectTrigger className="h-8 w-24 text-xs" aria-label="Observation limit">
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

      <DataSourceBanner error={obsQuery.error} hasStaleData={items.length > 0} />

      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground font-mono">
        <span>Showing {items.length} observation(s) (limit {limit})</span>
        {pagination?.has_next ? (
          <span>More records available · next_cursor: {pagination.next_cursor ?? "—"}</span>
        ) : null}
      </div>

      {obsQuery.error && items.length === 0 ? (
        <ErrorState
          title="Unable to load evidence"
          message={
            obsQuery.error instanceof Error ? obsQuery.error.message : "Backend unavailable"
          }
          onRetry={() => void obsQuery.refetch()}
        />
      ) : items.length === 0 ? (
        <EmptyState
          title="No evidence records"
          description="No metric, log, or span observations matched the selected filter."
        />
      ) : (
        <div className="space-y-4">
          {items.map((obs) => {
            const meta = ObservationKindMeta(obs.kind);
            const KindIcon = meta.Icon;
            const attributeEntries = Object.entries(obs.attributes);

            return (
              <Card key={obs.id} className="overflow-hidden">
                <CardHeader className="border-b border-border/70 bg-muted/20 pb-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge variant="outline" className={`gap-1 font-mono text-[10px] uppercase ${meta.badgeClass}`}>
                        <KindIcon className="size-3" aria-hidden="true" />
                        {obs.kind}
                      </Badge>
                      <span className="font-mono text-xs font-semibold text-foreground">
                        {obs.id}
                      </span>
                      <Badge variant="secondary" className="font-mono text-[10px]">
                        {obs.service}
                      </Badge>
                      {obs.trace_id ? (
                        <Badge variant="outline" className="gap-1 font-mono text-[10px]">
                          <Waypoints className="size-2.5" aria-hidden="true" />
                          trace: {obs.trace_id}
                        </Badge>
                      ) : null}
                    </div>
                    <span className="inline-flex items-center gap-1 font-mono text-xs text-muted-foreground tabular-nums">
                      <Clock className="size-3" aria-hidden="true" />
                      {formatBstDateTime(obs.timestamp)}
                    </span>
                  </div>
                  <CardDescription className="pt-1 text-sm font-medium text-foreground">
                    {obs.summary}
                  </CardDescription>
                </CardHeader>

                <CardContent className="space-y-4 pt-4 text-xs">
                  <div className="overflow-hidden rounded-lg border border-border bg-background/60">
                    <div className="flex items-center justify-between border-b border-border bg-muted/40 px-3 py-1.5">
                      <span className="font-mono text-[11px] font-medium text-muted-foreground">
                        {meta.queryLabel}
                      </span>
                      <CopyQueryButton text={obs.query_text} />
                    </div>
                    <pre className="overflow-x-auto p-3 font-mono text-xs leading-relaxed text-foreground">
                      {obs.query_text}
                    </pre>
                  </div>

                  <div className="space-y-2">
                    <div className="text-[11px] font-semibold tracking-wider text-muted-foreground uppercase">
                      Signal Attributes
                    </div>
                    <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                      {attributeEntries.map(([key, value]) => (
                        <div
                          key={key}
                          className={`flex items-center justify-between gap-3 rounded-md border px-2.5 py-2 ${formatAttributeHighlight(
                            key,
                            value
                          )}`}
                        >
                          <span className="truncate font-mono text-[11px] text-muted-foreground">
                            {key}
                          </span>
                          <span className="max-w-[60%] truncate font-mono text-xs font-medium tabular-nums">
                            {String(value)}
                          </span>
                        </div>
                      ))}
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

function revisionSourceIcon(source: RevisionDto["source"]) {
  if (source === "git") return GitCommitHorizontal;
  if (source === "gitops") return GitPullRequest;
  if (source === "k8s_audit") return ShieldAlert;
  return Flag;
}

export function ChangesView() {
  const [source, setSource] = useState<string>("ALL");
  const [objectName, setObjectName] = useState<string>("");
  const [limit, setLimit] = useState<number>(20);
  const revisionsQuery = useRevisionsQuery({
    source: source === "ALL" ? undefined : source,
    object_name: objectName.trim() || undefined,
    limit,
  });

  if (revisionsQuery.isLoading) {
    return <LoadingState label="Loading change revisions..." rows={4} />;
  }

  const items = revisionsQuery.data?.items ?? [];
  const pagination = revisionsQuery.data?.pagination;

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="flex items-center gap-2 text-lg font-semibold tracking-tight">
            <GitCommitHorizontal className="size-4 text-primary" aria-hidden="true" />
            Changes &amp; Revisions
          </h1>
          <p className="text-xs text-muted-foreground">
            GitHub-style diffs across Git, GitOps, Kubernetes audit logs, and feature flags
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Input
            value={objectName}
            onChange={(e) => setObjectName(e.target.value)}
            placeholder="Filter object_name..."
            className="h-8 w-44 text-xs"
            aria-label="Filter revisions by object name"
          />

          <Select value={source} onValueChange={(v) => setSource(v ?? "ALL")}>
            <SelectTrigger className="h-8 w-40 text-xs" aria-label="Filter change source">
              <SelectValue placeholder="Source" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="ALL">All 4 sources</SelectItem>
              <SelectItem value="git">git</SelectItem>
              <SelectItem value="gitops">gitops</SelectItem>
              <SelectItem value="k8s_audit">k8s_audit</SelectItem>
              <SelectItem value="feature_flag">feature_flag</SelectItem>
            </SelectContent>
          </Select>

          <Select value={String(limit)} onValueChange={(v) => setLimit(Number(v ?? 50))}>
            <SelectTrigger className="h-8 w-24 text-xs" aria-label="Revision limit">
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

      <DataSourceBanner error={revisionsQuery.error} hasStaleData={items.length > 0} />

      <div className="flex flex-wrap items-center justify-between gap-2 font-mono text-xs text-muted-foreground">
        <span>Showing {items.length} revision(s) (limit {limit})</span>
        {pagination?.has_next ? (
          <span>More revisions available · next_cursor: {pagination.next_cursor ?? "—"}</span>
        ) : null}
      </div>

      {revisionsQuery.error && items.length === 0 ? (
        <ErrorState
          title="Unable to load changes"
          message={
            revisionsQuery.error instanceof Error
              ? revisionsQuery.error.message
              : "Backend unavailable"
          }
          onRetry={() => void revisionsQuery.refetch()}
        />
      ) : items.length === 0 ? (
        <EmptyState
          title="No changes found"
          description="No revisions matched the selected change source."
        />
      ) : (
        <div className="space-y-4">
          {items.map((rev) => {
            const SourceIcon = revisionSourceIcon(rev.source);
            return (
              <Card key={rev.id}>
                <CardHeader className="pb-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge variant="outline" className="gap-1 font-mono text-[10px]">
                        <SourceIcon className="size-3" aria-hidden="true" />
                        {rev.source}
                      </Badge>
                      <span className="font-mono text-xs font-semibold text-foreground">
                        {rev.id}
                      </span>
                      <Badge variant="secondary" className="font-mono text-[10px]">
                        {rev.object_kind}/{rev.object_name}
                      </Badge>
                      {rev.is_emergency ? (
                        <Badge
                          variant="outline"
                          className="gap-1 border-status-review/50 bg-status-review/10 font-mono text-[10px] text-status-review"
                        >
                          <AlertTriangle className="size-2.5" aria-hidden="true" />
                          EMERGENCY {rev.change_record}
                        </Badge>
                      ) : null}
                    </div>
                    <span className="inline-flex items-center gap-1 font-mono text-xs text-muted-foreground tabular-nums">
                      <Clock className="size-3" aria-hidden="true" />
                      Committed {formatBstDateTime(rev.committed_at)}
                    </span>
                  </div>

                  <CardDescription className="pt-1 text-xs text-foreground">
                    {rev.message}
                  </CardDescription>

                  <div className="flex flex-wrap gap-x-4 gap-y-1 font-mono text-[11px] text-muted-foreground">
                    <span>Author: {rev.author}</span>
                    {rev.merged_by ? <span>Merged by: {rev.merged_by}</span> : null}
                    {rev.synced_at ? (
                      <span>Synced: {formatBstDateTime(rev.synced_at)}</span>
                    ) : null}
                  </div>
                </CardHeader>

                <CardContent>
                  <GitHubDiffView
                    filePath={`${rev.object_kind}/${rev.object_name}`}
                    before={rev.diff_before}
                    after={rev.diff_after}
                  />
                </CardContent>
              </Card>
            );
          })}
        </div>
      )}
    </div>
  );
}
