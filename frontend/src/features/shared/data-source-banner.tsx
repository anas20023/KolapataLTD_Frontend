import {
  AlertOctagon,
  AlertTriangle,
  Info,
  Radio,
} from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { ApiError } from "@/lib/api";
import type { Severity } from "@/types/api";

export function DataSourceBanner({
  error,
  hasStaleData,
}: {
  error?: unknown;
  hasStaleData?: boolean;
}) {
  if (error instanceof ApiError && error.isUnavailable && hasStaleData) {
    const isTimeout = error.code === "REQUEST_TIMEOUT";
    return (
      <Alert className="border-status-review/40 bg-status-review/10">
        <AlertTriangle className="size-4 text-status-review" aria-hidden="true" />
        <AlertTitle className="text-xs font-semibold">
          {isTimeout ? "Stale Snapshot (Request Timeout)" : "Stale Snapshot (Backend 503)"}
        </AlertTitle>
        <AlertDescription className="text-xs">
          {error.detail || error.message} Showing last known cached telemetry.
        </AlertDescription>
      </Alert>
    );
  }

  return (
    <div className="flex items-center justify-between gap-2 rounded-lg border border-border px-3 py-1.5 text-xs text-muted-foreground">
      <div className="flex items-center gap-2">
        <Radio className="size-3.5 text-status-verified" aria-hidden="true" />
        <span>Connected to live backend API transport</span>
      </div>
      <Badge variant="outline" className="font-mono text-[10px]">
        SOURCE: LIVE
      </Badge>
    </div>
  );
}

export function SeverityBadge({ severity }: { severity: Severity }) {
  const config: Record<
    Severity,
    { className: string; Icon: typeof AlertOctagon }
  > = {
    "SEV-1": {
      className: "border-status-critical/50 bg-status-critical/10 text-status-critical",
      Icon: AlertOctagon,
    },
    "SEV-2": {
      className: "border-status-review/50 bg-status-review/10 text-status-review",
      Icon: AlertTriangle,
    },
    "SEV-3": {
      className: "border-status-info/50 bg-status-info/10 text-status-info",
      Icon: Info,
    },
    UNATTRIBUTED: {
      className: "border-border bg-muted/40 text-muted-foreground",
      Icon: Info,
    },
  };
  const { className, Icon } = config[severity];

  return (
    <Badge variant="outline" className={`gap-1 font-mono text-[11px] ${className}`}>
      <Icon className="size-3" aria-hidden="true" />
      {severity}
    </Badge>
  );
}
