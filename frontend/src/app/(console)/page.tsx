import { Badge } from "@/components/ui/badge";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { EmptyState } from "@/components/ui/state-blocks";
import { formatBstDateTime, formatDurationSeconds, formatPercent } from "@/lib/format";

export default function ConsoleOverviewPage() {
  const bootstrapTimestamp = "2026-12-04T09:30:00.000Z";

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-lg font-semibold tracking-tight">
            Operations Overview
          </h1>
          <p className="text-xs text-muted-foreground">
            Kolapata Pay SRE Console — Phase 01 design system &amp; shell bootstrap
          </p>
        </div>
        <Badge variant="outline" className="w-fit font-mono text-[11px] tabular-nums">
          UTC → {formatBstDateTime(bootstrapTimestamp)}
        </Badge>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Card>
          <CardHeader className="pb-2">
            <CardDescription className="text-xs">Monitored Services</CardDescription>
            <CardTitle className="font-mono text-2xl tabular-nums">8 / 22</CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-muted-foreground">
            Core payment path + off-edge dependencies
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardDescription className="text-xs">SLI Target Baseline</CardDescription>
            <CardTitle className="font-mono text-2xl tabular-nums">
              {formatPercent(0.999, 2)}
            </CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-muted-foreground">
            Paired-window error budget burn tracking
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardDescription className="text-xs">Human Recency Guard</CardDescription>
            <CardTitle className="font-mono text-2xl tabular-nums">
              {formatDurationSeconds(1800)}
            </CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-muted-foreground">
            Deterministic hold on recent human changes
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardDescription className="text-xs">API Integration</CardDescription>
            <CardTitle className="font-mono text-2xl tabular-nums">Phase 02</CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-muted-foreground">
            Awaiting typed client &amp; SSE event stream
          </CardContent>
        </Card>
      </div>

      <EmptyState
        title="No live telemetry bound yet"
        description="API client, OpenAPI types, and SSE event stream will be wired in Phase 02 (02-api-state). Overview panels and incident tables follow in Phase 03."
      />
    </div>
  );
}
