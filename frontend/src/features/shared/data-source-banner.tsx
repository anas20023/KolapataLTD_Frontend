import { AlertTriangle, Database, Radio } from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { ApiError, isMockModeEnabled } from "@/lib/api";
import type { Severity } from "@/types/api";

export function DataSourceBanner({
  error,
  hasStaleData,
}: {
  error?: unknown;
  hasStaleData?: boolean;
}) {
  if (error instanceof ApiError && error.isUnavailable && hasStaleData) {
    return (
      <Alert className="border-status-review/40 bg-status-review/10">
        <AlertTriangle className="size-4 text-status-review" aria-hidden="true" />
        <AlertTitle className="text-xs font-semibold">
          Stale Snapshot (Backend 503)
        </AlertTitle>
        <AlertDescription className="text-xs">
          {error.detail || error.message} Showing last known cached telemetry.
        </AlertDescription>
      </Alert>
    );
  }

  if (isMockModeEnabled()) {
    return (
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-status-info/30 bg-status-info/5 px-3 py-2 text-xs">
        <div className="flex items-center gap-2">
          <Database className="size-3.5 text-status-info" aria-hidden="true" />
          <span className="font-medium text-foreground">
            MOCK DATA ACTIVE
          </span>
          <span className="text-muted-foreground">
            Rendering Kolapata Pay fixture snapshots via{" "}
            <code className="font-mono text-[11px]">src/lib/mock-adapter.ts</code>. Set{" "}
            <code className="font-mono text-[11px]">NEXT_PUBLIC_MOCK_MODE=false</code> to
            bind the FastAPI backend.
          </span>
        </div>
        <Badge variant="outline" className="font-mono text-[10px]">
          SOURCE: MOCK
        </Badge>
      </div>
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
  const styles: Record<Severity, string> = {
    "SEV-1": "border-status-critical/50 bg-status-critical/10 text-status-critical",
    "SEV-2": "border-status-review/50 bg-status-review/10 text-status-review",
    "SEV-3": "border-status-info/50 bg-status-info/10 text-status-info",
  };
  return (
    <Badge variant="outline" className={`font-mono text-[11px] ${styles[severity]}`}>
      {severity}
    </Badge>
  );
}
