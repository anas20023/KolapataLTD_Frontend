import { SessionManager } from "@/features/auth/session-manager";

export default function SettingsPage() {
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-lg font-semibold tracking-tight">
          Settings &amp; Session Management
        </h1>
        <p className="text-xs text-muted-foreground">
          Manage your active operator sessions and Better Auth security state.
        </p>
      </div>
      <SessionManager />
    </div>
  );
}
