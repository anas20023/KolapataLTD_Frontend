import { Suspense } from "react";
import { AuthGuard } from "@/components/shell/auth-guard";
import { ConsoleShell } from "@/components/shell/console-shell";
import { LoadingState } from "@/components/ui/state-blocks";

// Auth-gated console layout validates session at request time.
export const instant = false;

export default function ConsoleLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <ConsoleShell>
      <Suspense fallback={<LoadingState label="Verifying operator session..." rows={4} />}>
        <AuthGuard>{children}</AuthGuard>
      </Suspense>
    </ConsoleShell>
  );
}
