"use client";

import Link from "next/link";
import {
  Activity,
  ArrowUpRight,
  CheckCircle2,
  CheckSquare,
  Clock,
  Flame,
  Gauge,
  LayoutDashboard,
  Server,
  ShieldAlert,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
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
  useAlertsQuery,
  useApprovalsQuery,
  useIncidentsQuery,
  usePlatformStatusQuery,
  useServicesQuery,
  useSloQuery,
} from "@/features/console/queries";
import { DataSourceBanner, SeverityBadge } from "@/features/shared/data-source-banner";
import { formatBstDateTime, formatPercent } from "@/lib/format";

export function OverviewView() {
  const servicesQuery = useServicesQuery();
  const incidentsQuery = useIncidentsQuery();
  const sloQuery = useSloQuery();
  const alertsQuery = useAlertsQuery();
  const approvalsQuery = useApprovalsQuery();
  const platformQuery = usePlatformStatusQuery();

  const isLoading =
    servicesQuery.isLoading &&
    sloQuery.isLoading &&
    alertsQuery.isLoading;

  const firstError =
    servicesQuery.error ||
    incidentsQuery.error ||
    sloQuery.error ||
    alertsQuery.error;

  if (isLoading) {
    return <LoadingState label="Loading operations overview..." rows={6} />;
  }

  const services = servicesQuery.data?.items ?? [];
  const incidents = incidentsQuery.data?.items ?? [];
  const totalIncidents = incidentsQuery.data?.total ?? incidents.length;
  const incidentsPagination = incidentsQuery.data?.pagination;
  const edgeSlo = sloQuery.data?.items.find((s) => s.service_id === "gateway-edge");
  const alerts = alertsQuery.data?.items ?? [];
  const pendingApprovals = (approvalsQuery.data?.items ?? []).filter(
    (a) => a.status === "pending"
  );

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="flex items-center gap-2 text-lg font-semibold tracking-tight">
            <LayoutDashboard className="size-4 text-primary" aria-hidden="true" />
            Operations Overview
          </h1>
          <p className="text-xs text-muted-foreground">
            Kolapata Pay SRE health, error budget burn, and active incident queue
          </p>
        </div>
        <Badge variant="outline" className="w-fit gap-1.5 font-mono text-[11px] tabular-nums">
          <Clock className="size-3 text-muted-foreground" aria-hidden="true" />
          Updated {formatBstDateTime(platformQuery.data?.updated_at)}
        </Badge>
      </div>

      <DataSourceBanner
        error={firstError}
        hasStaleData={services.length > 0 || incidents.length > 0}
      />

      {firstError && services.length === 0 ? (
        <ErrorState
          title="Unable to reach operations API"
          message={firstError instanceof Error ? firstError.message : "Backend unavailable."}
          onRetry={() => {
            void servicesQuery.refetch();
            void incidentsQuery.refetch();
            void sloQuery.refetch();
            void alertsQuery.refetch();
          }}
        />
      ) : null}

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Card>
          <CardHeader className="pb-2">
            <CardDescription className="flex items-center justify-between text-xs">
              <span>Total Incidents</span>
              <ShieldAlert className="size-3.5 text-status-critical" aria-hidden="true" />
            </CardDescription>
            <CardTitle className="font-mono text-2xl tabular-nums">
              {totalIncidents.toLocaleString()}
            </CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-muted-foreground">
            Page 1 ({incidents.length} shown) ·{" "}
            {incidents.filter((i) => i.severity === "SEV-1").length} SEV-1 on page
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardDescription className="flex items-center justify-between text-xs">
              <span>Corrected Edge SLI</span>
              <Gauge className="size-3.5 text-status-verified" aria-hidden="true" />
            </CardDescription>
            <CardTitle className="font-mono text-2xl tabular-nums">
              {formatPercent(edgeSlo?.corrected_sli, 2)}
            </CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-muted-foreground">
            Target {formatPercent(edgeSlo?.objective ?? 0.999, 1)} · Budget left{" "}
            {edgeSlo?.remaining_budget_pct !== null &&
            edgeSlo?.remaining_budget_pct !== undefined
              ? `${edgeSlo.remaining_budget_pct.toFixed(1)}%`
              : "—"}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardDescription className="flex items-center justify-between text-xs">
              <span>Pending Approvals</span>
              <CheckSquare className="size-3.5 text-status-review" aria-hidden="true" />
            </CardDescription>
            <CardTitle className="font-mono text-2xl tabular-nums">
              {pendingApprovals.length}
            </CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-muted-foreground">
            Human authorization required before execution
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardDescription className="flex items-center justify-between text-xs">
              <span>Platform Health</span>
              <Server className="size-3.5 text-status-info" aria-hidden="true" />
            </CardDescription>
            <CardTitle className="font-mono text-2xl tabular-nums">
              {platformQuery.data
                ? `${platformQuery.data.api_instances.filter((i) => i.status === "ready").length}/${platformQuery.data.api_instances.length} API`
                : "—"}
            </CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-muted-foreground">
            Worker heartbeat {platformQuery.data?.worker_heartbeat_age_s ?? "—"}s · LLM{" "}
            {platformQuery.data?.llm_adapter_status ?? "—"}
          </CardContent>
        </Card>
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        {alerts.map((alert) => {
          const isFiring = alert.state === "firing";
          return (
            <Card key={alert.id}>
              <CardHeader className="pb-2">
                <div className="flex items-center justify-between gap-2">
                  <CardTitle className="flex items-center gap-1.5 text-sm">
                    {isFiring ? (
                      <Flame className="size-3.5 text-status-critical" aria-hidden="true" />
                    ) : (
                      <CheckCircle2 className="size-3.5 text-status-verified" aria-hidden="true" />
                    )}
                    {alert.name}
                  </CardTitle>
                  <Badge
                    variant="outline"
                    className={`font-mono text-[10px] ${
                      isFiring
                        ? "border-status-critical/50 bg-status-critical/10 text-status-critical"
                        : "border-status-verified/50 bg-status-verified/10 text-status-verified"
                    }`}
                  >
                    {alert.state.toUpperCase()}
                  </Badge>
                </div>
                <CardDescription className="font-mono text-[11px]">
                  Window: {alert.window} · Evidence: {alert.evidence_id}
                </CardDescription>
              </CardHeader>
              <CardContent className="text-xs text-muted-foreground">
                {alert.condition}
              </CardContent>
            </Card>
          );
        })}
      </div>

      <Card>
        <CardHeader className="flex flex-row items-center justify-between">
          <div>
            <CardTitle className="flex items-center gap-2 text-base">
              <ShieldAlert className="size-4 text-primary" aria-hidden="true" />
              Incidents ({totalIncidents.toLocaleString()} total)
            </CardTitle>
            <CardDescription className="text-xs">
              Showing {incidents.length} on page 1
              {incidentsPagination?.total_pages
                ? ` of ${incidentsPagination.total_pages} (${incidentsPagination.page_size} per page)`
                : ""}
            </CardDescription>
          </div>
          <Link
            href="/incidents"
            className="inline-flex items-center gap-1 text-xs font-medium text-primary hover:underline"
          >
            View all {totalIncidents.toLocaleString()}
            <ArrowUpRight className="size-3.5" aria-hidden="true" />
          </Link>
        </CardHeader>
        <CardContent>
          {incidentsQuery.isLoading ? (
            <LoadingState label="Loading incidents..." rows={4} />
          ) : incidentsQuery.error && incidents.length === 0 ? (
            <ErrorState
              title="Unable to load incidents"
              message={
                incidentsQuery.error instanceof Error
                  ? incidentsQuery.error.message
                  : "Backend request timed out or failed"
              }
              onRetry={() => void incidentsQuery.refetch()}
            />
          ) : incidents.length === 0 ? (
            <EmptyState
              title="No active incidents"
              description="No incidents matched the current query."
            />
          ) : (
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>ID</TableHead>
                    <TableHead>Severity</TableHead>
                    <TableHead>Service</TableHead>
                    <TableHead>Summary</TableHead>
                    <TableHead>Lifecycle</TableHead>
                    <TableHead>Review</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {incidents.map((inc) => (
                    <TableRow key={inc.id}>
                      <TableCell className="whitespace-nowrap font-mono text-xs">
                        <Link
                          href={`/incidents/${inc.id}`}
                          className="inline-flex items-center gap-1 font-medium text-primary underline-offset-4 hover:underline"
                        >
                          {inc.id}
                          <ArrowUpRight className="size-3" aria-hidden="true" />
                        </Link>
                      </TableCell>
                      <TableCell className="whitespace-nowrap">
                        <SeverityBadge severity={inc.severity} />
                      </TableCell>
                      <TableCell className="whitespace-nowrap font-mono text-xs">
                        {inc.primary_service}
                      </TableCell>
                      <TableCell className="min-w-[240px] max-w-md text-xs leading-relaxed">
                        {inc.summary}
                      </TableCell>
                      <TableCell className="whitespace-nowrap">
                        <Badge variant="secondary" className="font-mono text-[10px]">
                          {inc.status}
                        </Badge>
                      </TableCell>
                      <TableCell className="whitespace-nowrap">
                        <Badge variant="outline" className="font-mono text-[10px]">
                          {inc.review_status}
                        </Badge>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <Activity className="size-4 text-primary" aria-hidden="true" />
            Modeled Kolapata Pay Services (8 / 22)
          </CardTitle>
          <CardDescription className="text-xs">
            Off-edge services report N/A for edge SLI rather than synthetic 100%.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Service</TableHead>
                  <TableHead>Tier</TableHead>
                  <TableHead>Owner</TableHead>
                  <TableHead className="text-right">RPS</TableHead>
                  <TableHead className="text-right">Edge Err</TableHead>
                  <TableHead className="text-right">Internal Err</TableHead>
                  <TableHead className="text-right">1h Burn</TableHead>
                  <TableHead className="text-right">Excluded</TableHead>
                  <TableHead>Readiness</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {services.map((svc) => (
                  <TableRow key={svc.id}>
                    <TableCell className="font-mono text-xs font-medium">
                      {svc.name}
                    </TableCell>
                    <TableCell className="font-mono text-xs">{svc.tier}</TableCell>
                    <TableCell className="text-xs text-muted-foreground">
                      {svc.owner}
                    </TableCell>
                    <TableCell className="text-right font-mono text-xs tabular-nums">
                      {svc.request_rate_rps ?? "—"}
                    </TableCell>
                    <TableCell className="text-right font-mono text-xs tabular-nums">
                      {svc.edge_member ? formatPercent(svc.user_visible_error_rate, 2) : "N/A"}
                    </TableCell>
                    <TableCell className="text-right font-mono text-xs tabular-nums">
                      {formatPercent(svc.internal_error_rate, 2)}
                    </TableCell>
                    <TableCell className="text-right font-mono text-xs tabular-nums">
                      {svc.burn_1h !== null ? `${svc.burn_1h.toFixed(1)}x` : "N/A"}
                    </TableCell>
                    <TableCell className="text-right font-mono text-xs tabular-nums">
                      {svc.excluded_count ?? "—"}
                    </TableCell>
                    <TableCell>
                      <Badge
                        variant="outline"
                        className={`gap-1 font-mono text-[10px] ${
                          svc.readiness === "ready"
                            ? "border-status-verified/40 text-status-verified"
                            : "border-status-review/50 text-status-review"
                        }`}
                      >
                        {svc.readiness === "ready" ? (
                          <CheckCircle2 className="size-2.5" aria-hidden="true" />
                        ) : (
                          <Activity className="size-2.5" aria-hidden="true" />
                        )}
                        {svc.readiness}
                      </Badge>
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
