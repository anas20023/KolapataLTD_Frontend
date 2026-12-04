"use client";

import { useState } from "react";
import Link from "next/link";
import {
  ArrowUpRight,
  Bell,
  ChevronLeft,
  ChevronRight,
  ChevronsLeft,
  ChevronsRight,
  Filter,
  ShieldAlert,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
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
import { formatBstDateTime, formatPercent } from "@/lib/format";

export function IncidentsView() {
  const [severity, setSeverity] = useState<string>("ALL");
  const [status, setStatus] = useState<string>("ALL");
  const [service, setService] = useState<string>("ALL");
  const [page, setPage] = useState<number>(1);
  const pageSize = 20;
  const [pageJump, setPageJump] = useState<string>("");

  const incidentsQuery = useIncidentsQuery({
    severity: severity === "ALL" ? undefined : severity,
    status: status === "ALL" ? undefined : status,
    service: service === "ALL" ? undefined : service,
    page,
    page_size: pageSize,
  });

  if (incidentsQuery.isLoading) {
    return <LoadingState label="Loading incidents..." rows={5} />;
  }

  const items = incidentsQuery.data?.items ?? [];
  const pagination = incidentsQuery.data?.pagination;
  const totalItems = pagination?.total_items ?? incidentsQuery.data?.total ?? items.length;
  const totalPages = pagination?.total_pages ?? (totalItems > 0 ? Math.ceil(totalItems / pageSize) : 0);
  const hasPrevious = pagination?.has_previous ?? page > 1;
  const hasNext = pagination?.has_next ?? page < totalPages;
  const rangeStart = totalItems === 0 ? 0 : (page - 1) * pageSize + 1;
  const rangeEnd = Math.min(totalItems, (page - 1) * pageSize + items.length);
  const hasLocalFilter = severity !== "ALL" || status !== "ALL" || service !== "ALL";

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
          <Select
            value={severity}
            onValueChange={(v) => {
              setSeverity(v ?? "ALL");
              setPage(1);
            }}
          >
            <SelectTrigger className="h-8 w-36 text-xs" aria-label="Filter by severity">
              <SelectValue placeholder="Severity" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="ALL">All severities</SelectItem>
              <SelectItem value="SEV-1">SEV-1</SelectItem>
              <SelectItem value="SEV-2">SEV-2</SelectItem>
              <SelectItem value="SEV-3">SEV-3</SelectItem>
              <SelectItem value="UNATTRIBUTED">UNATTRIBUTED</SelectItem>
            </SelectContent>
          </Select>

          <Select
            value={status}
            onValueChange={(v) => {
              setStatus(v ?? "ALL");
              setPage(1);
            }}
          >
            <SelectTrigger className="h-8 w-44 text-xs" aria-label="Filter by status">
              <SelectValue placeholder="Status" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="ALL">All statuses</SelectItem>
              <SelectItem value="DETECTED">DETECTED</SelectItem>
              <SelectItem value="ATTRIBUTED">ATTRIBUTED</SelectItem>
              <SelectItem value="NEEDS_REVIEW">NEEDS_REVIEW</SelectItem>
              <SelectItem value="PLANNING">PLANNING</SelectItem>
              <SelectItem value="AWAITING_APPROVAL">AWAITING_APPROVAL</SelectItem>
              <SelectItem value="EXECUTING">EXECUTING</SelectItem>
              <SelectItem value="VERIFYING">VERIFYING</SelectItem>
              <SelectItem value="RESOLVED">RESOLVED</SelectItem>
              <SelectItem value="ESCALATED">ESCALATED</SelectItem>
            </SelectContent>
          </Select>

          <Select
            value={service}
            onValueChange={(v) => {
              setService(v ?? "ALL");
              setPage(1);
            }}
          >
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
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
          <CardTitle className="text-base">
            Incident Queue ({totalItems.toLocaleString()} total)
          </CardTitle>
          <div className="flex flex-wrap items-center gap-2 font-mono text-xs text-muted-foreground tabular-nums">
            <span>
              Showing {rangeStart}–{rangeEnd} of {totalItems.toLocaleString()} (20 per page)
            </span>
            {hasLocalFilter ? (
              <Badge variant="outline" className="text-[10px]">
                Filtered on page {page}
              </Badge>
            ) : null}
          </div>
        </CardHeader>
        <CardContent className="space-y-4">
          {items.length === 0 ? (
            <EmptyState
              title="No matching incidents"
              description="Adjust severity, status, or service filters to view other incidents."
            />
          ) : (
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>ID</TableHead>
                    <TableHead>Severity</TableHead>
                    <TableHead>Service / Route</TableHead>
                    <TableHead>Summary / Cause</TableHead>
                    <TableHead>Alerts</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead>Budget Used</TableHead>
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
                      <TableCell className="min-w-[150px] font-mono text-xs">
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
                          {inc.alert_count ?? "—"}
                        </Badge>
                      </TableCell>
                      <TableCell className="whitespace-nowrap">
                        <Badge variant="secondary" className="font-mono text-[10px]">
                          {inc.status}
                        </Badge>
                      </TableCell>
                      <TableCell className="whitespace-nowrap font-mono text-xs tabular-nums">
                        {formatPercent(inc.error_budget_consumed, 2)}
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

          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border pt-3 text-xs text-muted-foreground">
            <span className="font-mono tabular-nums">
              Page {totalPages === 0 ? 0 : page} of {totalPages} · {totalItems.toLocaleString()} total
            </span>
            <div className="flex flex-wrap items-center gap-1.5">
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  const parsed = Number(pageJump);
                  if (Number.isFinite(parsed) && parsed >= 1 && parsed <= totalPages) {
                    setPage(parsed);
                    setPageJump("");
                  }
                }}
                className="mr-2 flex items-center gap-1.5"
              >
                <Input
                  type="number"
                  min={1}
                  max={Math.max(1, totalPages)}
                  value={pageJump}
                  onChange={(e) => setPageJump(e.target.value)}
                  placeholder="Page #"
                  className="h-7 w-20 font-mono text-xs"
                  aria-label="Jump to page number"
                />
                <Button type="submit" variant="outline" size="xs">
                  Go
                </Button>
              </form>
              <Button
                type="button"
                variant="outline"
                size="xs"
                disabled={!hasPrevious}
                onClick={() => setPage(1)}
                aria-label="First page"
              >
                <ChevronsLeft className="size-3.5" aria-hidden="true" />
              </Button>
              <Button
                type="button"
                variant="outline"
                size="xs"
                disabled={!hasPrevious}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
              >
                <ChevronLeft className="size-3.5" aria-hidden="true" />
                Previous
              </Button>
              <Button
                type="button"
                variant="outline"
                size="xs"
                disabled={!hasNext}
                onClick={() => setPage((p) => p + 1)}
              >
                Next
                <ChevronRight className="size-3.5" aria-hidden="true" />
              </Button>
              <Button
                type="button"
                variant="outline"
                size="xs"
                disabled={!hasNext || totalPages === 0}
                onClick={() => setPage(totalPages)}
                aria-label="Last page"
              >
                <ChevronsRight className="size-3.5" aria-hidden="true" />
              </Button>
            </div>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
