"use client";

import { useState } from "react";
import Link from "next/link";
import { ArrowUpRight, Bell, Filter, ShieldAlert } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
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
import { useIncidentsQuery } from "@/features/console/queries";
import { DataSourceBanner, SeverityBadge } from "@/features/shared/data-source-banner";
import { formatBstDateTime } from "@/lib/format";

export function IncidentsView() {
  const [severity, setSeverity] = useState<string>("ALL");
  const [service, setService] = useState<string>("ALL");

  const incidentsQuery = useIncidentsQuery({
    severity: severity === "ALL" ? undefined : severity,
    service: service === "ALL" ? undefined : service,
  });

  if (incidentsQuery.isLoading) {
    return <LoadingState label="Loading incidents..." rows={5} />;
  }

  const items = incidentsQuery.data?.items ?? [];

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="flex items-center gap-2 text-lg font-semibold tracking-tight">
            <ShieldAlert className="size-4 text-primary" aria-hidden="true" />
            Incidents
          </h1>
          <p className="text-xs text-muted-foreground">
            Correlated incidents grouped by shared cause, with separate lifecycle and review state
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Filter className="hidden size-3.5 text-muted-foreground sm:block" aria-hidden="true" />
          <Select value={severity} onValueChange={(v) => setSeverity(v ?? "ALL")}>
            <SelectTrigger className="h-8 w-36 text-xs" aria-label="Filter by severity">
              <SelectValue placeholder="Severity" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="ALL">All severities</SelectItem>
              <SelectItem value="SEV-1">SEV-1</SelectItem>
              <SelectItem value="SEV-2">SEV-2</SelectItem>
              <SelectItem value="SEV-3">SEV-3</SelectItem>
            </SelectContent>
          </Select>

          <Select value={service} onValueChange={(v) => setService(v ?? "ALL")}>
            <SelectTrigger className="h-8 w-44 text-xs" aria-label="Filter by service">
              <SelectValue placeholder="Service" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="ALL">All services</SelectItem>
              <SelectItem value="ledger-service">ledger-service</SelectItem>
              <SelectItem value="payments-api">payments-api</SelectItem>
              <SelectItem value="gateway-edge">gateway-edge</SelectItem>
            </SelectContent>
          </Select>
        </div>
      </div>

      <DataSourceBanner error={incidentsQuery.error} hasStaleData={items.length > 0} />

      {incidentsQuery.error && items.length === 0 ? (
        <ErrorState
          title="Unable to load incidents"
          message={
            incidentsQuery.error instanceof Error
              ? incidentsQuery.error.message
              : "Backend unavailable"
          }
          onRetry={() => void incidentsQuery.refetch()}
        />
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Incident Queue ({items.length})</CardTitle>
        </CardHeader>
        <CardContent>
          {items.length === 0 ? (
            <EmptyState
              title="No matching incidents"
              description="Adjust severity or service filters to view other incidents."
            />
          ) : (
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>ID</TableHead>
                    <TableHead>Severity</TableHead>
                    <TableHead>Service / Route</TableHead>
                    <TableHead>Cause vs Symptom</TableHead>
                    <TableHead>Alerts</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead>Review</TableHead>
                    <TableHead>Updated (BST)</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {items.map((inc) => (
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
                      <TableCell className="min-w-[160px] font-mono text-xs">
                        <div className="whitespace-nowrap">{inc.primary_service}</div>
                        <div className="text-[11px] text-muted-foreground break-all">
                          {inc.affected_route}
                        </div>
                      </TableCell>
                      <TableCell className="min-w-[240px] max-w-sm text-xs leading-relaxed">
                        {inc.cause_vs_symptom}
                      </TableCell>
                      <TableCell className="whitespace-nowrap">
                        <Badge variant="outline" className="gap-1 font-mono text-[10px] tabular-nums">
                          <Bell className="size-2.5 text-muted-foreground" aria-hidden="true" />
                          {inc.alert_count}
                        </Badge>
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
                      <TableCell className="whitespace-nowrap font-mono text-xs tabular-nums">
                        {formatBstDateTime(inc.updated_at)}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
