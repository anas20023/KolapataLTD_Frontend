"use client";

import { useState } from "react";
import { Badge } from "@/components/ui/badge";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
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
  useObservationsQuery,
  useRevisionsQuery,
  useServicesQuery,
  useSloQuery,
  useTopologyQuery,
} from "@/features/console/queries";
import { DataSourceBanner } from "@/features/shared/data-source-banner";
import { formatBstDateTime, formatPercent } from "@/lib/format";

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
        <h1 className="text-lg font-semibold tracking-tight">Services &amp; SLO</h1>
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
              <div className="flex items-center justify-between">
                <CardTitle className="font-mono text-sm">{slo.service_id}</CardTitle>
                <Badge variant="outline" className="font-mono text-[11px] tabular-nums">
                  Budget left: {slo.remaining_budget_pct.toFixed(1)}%
                </Badge>
              </div>
              <CardDescription className="text-xs">
                Raw SLI {formatPercent(slo.raw_sli, 2)} · Corrected SLI{" "}
                {formatPercent(slo.corrected_sli, 2)} ({slo.numerator_good.toLocaleString()}/
                {slo.denominator_total.toLocaleString()})
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-3 text-xs">
              <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                {slo.windows.map((w) => (
                  <div key={w.window} className="rounded-md border border-border p-2">
                    <div className="font-mono text-[11px] text-muted-foreground">
                      {w.window}
                    </div>
                    <div className="font-mono text-sm font-medium tabular-nums">
                      {w.burn_rate !== null ? `${w.burn_rate}x` : "—"}
                    </div>
                    <div className="text-[10px] text-muted-foreground">
                      Limit {w.threshold}x {!w.sufficient_data ? "· gap" : ""}
                    </div>
                  </div>
                ))}
              </div>
              {slo.exclusions.length > 0 ? (
                <div className="space-y-1 border-t border-border pt-2">
                  <div className="font-medium">Exclusions &amp; Counterfactuals</div>
                  {slo.exclusions.map((ex) => (
                    <div
                      key={ex.kind}
                      className="flex justify-between text-muted-foreground"
                    >
                      <span>{ex.kind}</span>
                      <span className="font-mono tabular-nums">
                        {ex.count.toLocaleString()} (without:{" "}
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
                    <TableCell className="font-mono text-xs">{s.name}</TableCell>
                    <TableCell className="text-xs text-muted-foreground">{s.owner}</TableCell>
                    <TableCell className="font-mono text-xs">{s.tier}</TableCell>
                    <TableCell className="text-right font-mono text-xs tabular-nums">
                      {s.replicas_ready}/{s.replicas_desired}
                    </TableCell>
                    <TableCell className="text-right font-mono text-xs tabular-nums">
                      {s.request_rate_rps}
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

export function TopologyView() {
  const topologyQuery = useTopologyQuery();

  if (topologyQuery.isLoading) {
    return <LoadingState label="Loading Kolapata Pay topology..." rows={4} />;
  }

  if (topologyQuery.error && !topologyQuery.data) {
    return (
      <ErrorState
        title="Unable to load topology"
        message={
          topologyQuery.error instanceof Error
            ? topologyQuery.error.message
            : "Backend unavailable"
        }
        onRetry={() => void topologyQuery.refetch()}
      />
    );
  }

  const nodes = topologyQuery.data?.nodes ?? [];
  const edges = topologyQuery.data?.edges ?? [];

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-lg font-semibold tracking-tight">Service Topology</h1>
        <p className="text-xs text-muted-foreground">
          Authoritative 8-service Kolapata Pay dependency graph (core edge path &amp; off-edge)
        </p>
      </div>

      <DataSourceBanner error={topologyQuery.error} hasStaleData={nodes.length > 0} />

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {nodes.map((n) => (
          <Card key={n.id}>
            <CardHeader className="pb-2">
              <div className="flex items-center justify-between gap-2">
                <CardTitle className="font-mono text-xs">{n.label}</CardTitle>
                <Badge variant="outline" className="font-mono text-[10px]">
                  {n.status}
                </Badge>
              </div>
              <CardDescription className="font-mono text-[11px]">
                Tier: {n.tier} · {n.rps} rps
              </CardDescription>
            </CardHeader>
            <CardContent className="font-mono text-xs text-muted-foreground tabular-nums">
              Edge error: {n.tier === "off-edge" ? "N/A" : formatPercent(n.error_rate, 2)}
            </CardContent>
          </Card>
        ))}
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Dependency Edges ({edges.length})</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Source</TableHead>
                  <TableHead>Target</TableHead>
                  <TableHead>Protocol</TableHead>
                  <TableHead className="text-right">RPS</TableHead>
                  <TableHead>Signal</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {edges.map((e) => (
                  <TableRow key={e.id}>
                    <TableCell className="font-mono text-xs">{e.source}</TableCell>
                    <TableCell className="font-mono text-xs">{e.target}</TableCell>
                    <TableCell className="text-xs">{e.protocol}</TableCell>
                    <TableCell className="text-right font-mono text-xs tabular-nums">
                      {e.rps}
                    </TableCell>
                    <TableCell className="font-mono text-xs text-muted-foreground">
                      {e.note || "normal"}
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

export function EvidenceView() {
  const [kind, setKind] = useState<string>("ALL");
  const obsQuery = useObservationsQuery({ kind: kind === "ALL" ? undefined : kind });

  if (obsQuery.isLoading) {
    return <LoadingState label="Loading observations..." rows={4} />;
  }

  const items = obsQuery.data?.items ?? [];

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-lg font-semibold tracking-tight">Evidence Explorer</h1>
          <p className="text-xs text-muted-foreground">
            Metrics, logs, and trace spans by stable observation ID
          </p>
        </div>

        <Select value={kind} onValueChange={(v) => setKind(v ?? "ALL")}>
          <SelectTrigger className="h-8 w-40 text-xs" aria-label="Filter evidence kind">
            <SelectValue placeholder="Kind" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="ALL">All signals</SelectItem>
            <SelectItem value="metric">Metrics</SelectItem>
            <SelectItem value="log">Logs</SelectItem>
            <SelectItem value="span">Spans</SelectItem>
          </SelectContent>
        </Select>
      </div>

      <DataSourceBanner error={obsQuery.error} hasStaleData={items.length > 0} />

      {obsQuery.error && items.length === 0 ? (
        <ErrorState
          title="Unable to load evidence"
          message={obsQuery.error instanceof Error ? obsQuery.error.message : "Backend unavailable"}
          onRetry={() => void obsQuery.refetch()}
        />
      ) : items.length === 0 ? (
        <EmptyState
          title="No evidence records"
          description="No metric, log, or span observations matched the selected filter."
        />
      ) : (
        <div className="space-y-3">
          {items.map((obs) => (
            <Card key={obs.id}>
              <CardHeader className="pb-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-xs font-semibold">{obs.id}</span>
                    <Badge variant="outline" className="font-mono text-[10px]">
                      {obs.kind}
                    </Badge>
                    <Badge variant="secondary" className="font-mono text-[10px]">
                      {obs.service}
                    </Badge>
                  </div>
                  <span className="font-mono text-xs text-muted-foreground tabular-nums">
                    {formatBstDateTime(obs.timestamp)}
                  </span>
                </div>
                <CardDescription className="text-xs text-foreground">
                  {obs.summary}
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-2 text-xs">
                <pre className="overflow-x-auto rounded-md border border-border bg-muted/40 p-2 font-mono text-[11px]">
                  {obs.query_text}
                </pre>
                <div className="font-mono text-[11px] text-muted-foreground">
                  {JSON.stringify(obs.attributes)}
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}

export function ChangesView() {
  const [source, setSource] = useState<string>("ALL");
  const revisionsQuery = useRevisionsQuery(source === "ALL" ? undefined : source);

  if (revisionsQuery.isLoading) {
    return <LoadingState label="Loading change revisions..." rows={4} />;
  }

  const items = revisionsQuery.data?.items ?? [];

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-lg font-semibold tracking-tight">Changes &amp; Revisions</h1>
          <p className="text-xs text-muted-foreground">
            Correlated events across Git, GitOps, Kubernetes audit logs, and feature flags
          </p>
        </div>

        <Select value={source} onValueChange={(v) => setSource(v ?? "ALL")}>
          <SelectTrigger className="h-8 w-44 text-xs" aria-label="Filter change source">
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
      </div>

      <DataSourceBanner error={revisionsQuery.error} hasStaleData={items.length > 0} />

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
        <div className="space-y-3">
          {items.map((rev) => (
            <Card key={rev.id}>
              <CardHeader className="pb-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-xs font-semibold">{rev.id}</span>
                    <Badge variant="outline" className="font-mono text-[10px]">
                      {rev.source}
                    </Badge>
                    <Badge variant="secondary" className="font-mono text-[10px]">
                      {rev.object_kind}/{rev.object_name}
                    </Badge>
                    {rev.is_emergency ? (
                      <Badge
                        variant="outline"
                        className="border-status-review/50 font-mono text-[10px] text-status-review"
                      >
                        EMERGENCY {rev.change_record}
                      </Badge>
                    ) : null}
                  </div>
                  <span className="font-mono text-xs text-muted-foreground tabular-nums">
                    Committed {formatBstDateTime(rev.committed_at)}
                  </span>
                </div>
                <CardDescription className="text-xs text-foreground">
                  {rev.message} · Author: <span className="font-mono">{rev.author}</span>
                  {rev.synced_at ? ` · Synced: ${formatBstDateTime(rev.synced_at)}` : ""}
                </CardDescription>
              </CardHeader>
              <CardContent className="grid gap-2 text-xs md:grid-cols-2">
                <pre className="overflow-x-auto rounded-md border border-border bg-muted/40 p-2.5 font-mono text-[11px]">
                  {`- before\n${rev.diff_before}`}
                </pre>
                <pre className="overflow-x-auto rounded-md border border-border bg-muted/40 p-2.5 font-mono text-[11px]">
                  {`+ after\n${rev.diff_after}`}
                </pre>
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
