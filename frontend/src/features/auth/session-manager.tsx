"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Laptop, LogOut, ShieldCheck, Trash2 } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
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
import { authClient, useSession } from "@/lib/auth-client";
import { formatBstDateTime } from "@/lib/format";

interface SessionRecord {
  id: string;
  token: string;
  userAgent?: string | null;
  ipAddress?: string | null;
  createdAt: Date | string;
  expiresAt: Date | string;
}

const SESSIONS_QUERY_KEY = ["auth", "sessions"] as const;

export function SessionManager() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const { data: currentSession } = useSession();
  const [actionError, setActionError] = useState<string | null>(null);
  const [busyToken, setBusyToken] = useState<string | null>(null);
  const [revokingOthers, setRevokingOthers] = useState(false);

  const {
    data: sessions = [],
    isLoading,
    error,
    refetch,
  } = useQuery<SessionRecord[]>({
    queryKey: SESSIONS_QUERY_KEY,
    queryFn: async () => {
      const { data, error: fetchError } = await authClient.listSessions();
      if (fetchError) {
        throw new Error(fetchError.message ?? "Unable to load active sessions.");
      }
      return (data as SessionRecord[]) ?? [];
    },
  });

  async function handleRevoke(token: string) {
    setActionError(null);
    setBusyToken(token);
    const { error: revokeError } = await authClient.revokeSession({ token });
    setBusyToken(null);
    if (revokeError) {
      setActionError(revokeError.message ?? "Failed to revoke session.");
      return;
    }
    if (token === currentSession?.session?.token) {
      router.push("/login");
      router.refresh();
      return;
    }
    await queryClient.invalidateQueries({ queryKey: SESSIONS_QUERY_KEY });
  }

  async function handleRevokeOthers() {
    setActionError(null);
    setRevokingOthers(true);
    const { error: revokeError } = await authClient.revokeOtherSessions();
    setRevokingOthers(false);
    if (revokeError) {
      setActionError(revokeError.message ?? "Failed to revoke other sessions.");
      return;
    }
    await queryClient.invalidateQueries({ queryKey: SESSIONS_QUERY_KEY });
  }

  async function handleSignOut() {
    await authClient.signOut();
    router.push("/login");
    router.refresh();
  }

  if (isLoading) {
    return <LoadingState label="Loading active sessions..." rows={3} />;
  }

  if (error) {
    return (
      <ErrorState
        title="Session fetch failed"
        message={error instanceof Error ? error.message : "Unable to load sessions."}
        onRetry={() => void refetch()}
      />
    );
  }

  return (
    <div className="space-y-4">
      {actionError ? (
        <ErrorState title="Session action failed" message={actionError} />
      ) : null}

      <Card>
        <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="space-y-1">
            <CardTitle className="flex items-center gap-2 text-base">
              <ShieldCheck className="size-4 text-status-verified" aria-hidden="true" />
              Active Operator Sessions
            </CardTitle>
            <CardDescription className="text-xs">
              Signed in as{" "}
              <span className="font-mono text-foreground">
                {currentSession?.user?.email ?? "unknown"}
              </span>
              . Sessions are persisted in PostgreSQL via Prisma ORM.
            </CardDescription>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={revokingOthers || sessions.length <= 1}
              onClick={() => void handleRevokeOthers()}
            >
              Revoke other sessions
            </Button>
            <Button
              type="button"
              variant="destructive"
              size="sm"
              onClick={() => void handleSignOut()}
            >
              <LogOut className="size-3.5" aria-hidden="true" />
              Sign out
            </Button>
          </div>
        </CardHeader>

        <CardContent>
          {sessions.length === 0 ? (
            <EmptyState
              title="No active sessions"
              description="No active Better Auth sessions were returned for this account."
            />
          ) : (
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Device / Agent</TableHead>
                    <TableHead>IP Address</TableHead>
                    <TableHead>Created (BST)</TableHead>
                    <TableHead>Expires (BST)</TableHead>
                    <TableHead className="text-right">Action</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {sessions.map((item) => {
                    const isCurrent = item.token === currentSession?.session?.token;
                    return (
                      <TableRow key={item.id}>
                        <TableCell className="min-w-[220px] max-w-xs">
                          <div className="flex min-w-0 items-start gap-2">
                            <Laptop className="mt-0.5 size-3.5 shrink-0 text-muted-foreground" aria-hidden="true" />
                            <div className="min-w-0 space-y-1">
                              <p className="break-all font-mono text-xs leading-relaxed">
                                {item.userAgent || "Unknown client"}
                              </p>
                              {isCurrent ? (
                                <Badge variant="secondary" className="text-[10px]">
                                  Current
                                </Badge>
                              ) : null}
                            </div>
                          </div>
                        </TableCell>
                        <TableCell className="whitespace-nowrap font-mono text-xs tabular-nums">
                          {item.ipAddress || "—"}
                        </TableCell>
                        <TableCell className="whitespace-nowrap font-mono text-xs tabular-nums">
                          {formatBstDateTime(item.createdAt)}
                        </TableCell>
                        <TableCell className="whitespace-nowrap font-mono text-xs tabular-nums">
                          {formatBstDateTime(item.expiresAt)}
                        </TableCell>
                        <TableCell className="whitespace-nowrap text-right">
                          <Button
                            type="button"
                            variant="ghost"
                            size="xs"
                            disabled={busyToken === item.token}
                            onClick={() => void handleRevoke(item.token)}
                          >
                            <Trash2 className="size-3" aria-hidden="true" />
                            {isCurrent ? "Sign out" : "Revoke"}
                          </Button>
                        </TableCell>
                      </TableRow>
                    );
                  })}
                </TableBody>
              </Table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
