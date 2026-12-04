"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  Bot,
  LogOut,
  Menu,
  Power,
  PowerOff,
  ShieldCheck,
  User,
} from "lucide-react";
import { ThemeToggle } from "@/components/shell/theme-toggle";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import {
  useAutonomyMutation,
  useKillSwitchMutation,
  usePlatformStatusQuery,
} from "@/features/console/queries";
import type { AutonomyLevel } from "@/types/api";
import { isMockModeEnabled } from "@/lib/api";
import { authClient, useSession } from "@/lib/auth-client";
import { subscribeConsoleEvents, type StreamConnectionState } from "@/lib/events";
import { formatBstTime } from "@/lib/format";
import { queryKeys } from "@/lib/query-keys";
import { useUiStore } from "@/stores/ui";

function BstClock() {
  const [clock, setClock] = useState<string>("--:--:-- BST");

  useEffect(() => {
    const update = () => setClock(formatBstTime(new Date()));
    update();
    const id = window.setInterval(update, 1000);
    return () => window.clearInterval(id);
  }, []);

  return (
    <span
      className="font-mono text-xs text-muted-foreground tabular-nums"
      aria-label="Current Bangladesh Standard Time"
    >
      {clock}
    </span>
  );
}

export function TopBar() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const { data: session } = useSession();
  const setMobileNavOpen = useUiStore((s) => s.setMobileNavOpen);
  const { data: platform, isError: platformError } = usePlatformStatusQuery();
  const killSwitchMutation = useKillSwitchMutation();
  const autonomyMutation = useAutonomyMutation();
  const [streamState, setStreamState] = useState<StreamConnectionState>(
    isMockModeEnabled() ? "mock" : "offline"
  );

  useEffect(() => {
    return subscribeConsoleEvents({
      onStateChange: setStreamState,
      onEvent: () => {
        void queryClient.invalidateQueries({ queryKey: queryKeys.platformStatus });
        void queryClient.invalidateQueries({ queryKey: queryKeys.incidents() });
        void queryClient.invalidateQueries({ queryKey: queryKeys.alerts });
      },
      onGap: () => {
        void queryClient.invalidateQueries({ queryKey: queryKeys.platformStatus });
        void queryClient.invalidateQueries({ queryKey: queryKeys.alerts });
        void queryClient.invalidateQueries({ queryKey: queryKeys.approvals });
      },
    });
  }, [queryClient]);

  const isMock = isMockModeEnabled();
  const killSwitchEngaged = platform?.kill_switch_engaged ?? false;
  const autonomyLabel = platform?.autonomy ?? "L2";

  async function handleSignOut() {
    await authClient.signOut();
    router.push("/login");
    router.refresh();
  }

  return (
    <header className="flex h-12 shrink-0 items-center justify-between gap-2 border-b border-border bg-card/60 px-3 sm:px-4">
      <div className="flex min-w-0 items-center gap-2">
        <Button
          type="button"
          variant="ghost"
          size="icon-sm"
          className="lg:hidden"
          onClick={() => setMobileNavOpen(true)}
          aria-label="Open navigation menu"
        >
          <Menu className="size-4" aria-hidden="true" />
        </Button>

        <Badge variant="outline" className="gap-1.5 font-mono text-[11px]">
          <span
            aria-hidden="true"
            className={`size-1.5 rounded-full ${
              isMock ? "bg-status-info" : "bg-status-verified"
            }`}
          />
          {isMock ? "MODE: MOCK" : "MODE: LIVE"}
        </Badge>

        <div className="hidden items-center gap-2 md:flex">
          <DropdownMenu>
            <DropdownMenuTrigger
              render={
                <Button
                  type="button"
                  variant="secondary"
                  size="xs"
                  disabled={autonomyMutation.isPending || platformError}
                  className="gap-1.5 font-mono text-[11px] font-normal"
                />
              }
            >
              <Bot className="size-3" aria-hidden="true" />
              <span>Autonomy: {autonomyLabel}</span>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="start">
              <DropdownMenuGroup>
                <DropdownMenuLabel className="text-xs">Autonomy Level</DropdownMenuLabel>
                <DropdownMenuSeparator />
                {(["L0", "L1", "L2", "L3"] as AutonomyLevel[]).map((lvl) => (
                  <DropdownMenuItem
                    key={lvl}
                    onClick={() => autonomyMutation.mutate(lvl)}
                    className="font-mono text-xs"
                  >
                    {lvl} {lvl === autonomyLabel ? "✓" : ""}
                  </DropdownMenuItem>
                ))}
              </DropdownMenuGroup>
            </DropdownMenuContent>
          </DropdownMenu>

          <Button
            type="button"
            variant="outline"
            size="xs"
            disabled={killSwitchMutation.isPending || platformError}
            onClick={() => killSwitchMutation.mutate(!killSwitchEngaged)}
            className={`gap-1.5 font-mono text-[11px] ${
              killSwitchEngaged
                ? "border-status-critical/60 bg-status-critical/10 text-status-critical"
                : "border-status-verified/40 text-foreground"
            }`}
          >
            {killSwitchEngaged ? (
              <Power className="size-3" aria-hidden="true" />
            ) : (
              <PowerOff className="size-3 text-status-verified" aria-hidden="true" />
            )}
            <span>{killSwitchEngaged ? "Kill Switch: ENGAGED" : "Kill Switch: Ready"}</span>
          </Button>
        </div>
      </div>

      <div className="flex shrink-0 items-center gap-2 sm:gap-3">
        <Tooltip>
          <TooltipTrigger
            render={
              <div className="hidden items-center gap-1.5 rounded-md border border-border px-2 py-1 text-[11px] text-muted-foreground sm:flex">
                <Activity
                  className={`size-3 ${
                    streamState === "connected" || (!platformError && streamState === "polling")
                      ? "text-status-verified"
                      : streamState === "mock"
                        ? "text-status-info"
                        : "text-status-review"
                  }`}
                  aria-hidden="true"
                />
                <span>
                  API:{" "}
                  {platformError
                    ? "Unavailable"
                    : streamState === "mock"
                      ? "Mock Adapter"
                      : streamState === "connected"
                        ? "SSE Live"
                        : "Live (Ready)"}
                </span>
              </div>
            }
          />
          <TooltipContent>
            {isMock
              ? "Development mock adapter active (NEXT_PUBLIC_MOCK_MODE=true)"
              : "Connected to backend /api/v1 & SSE /events"}
          </TooltipContent>
        </Tooltip>

        <BstClock />

        <ThemeToggle />

        <DropdownMenu>
          <DropdownMenuTrigger
            render={
              <Button
                type="button"
                variant="outline"
                size="sm"
                className="gap-1.5 text-xs"
                aria-label="Operator account menu"
              >
                <User className="size-3.5" aria-hidden="true" />
                <span className="hidden max-w-32 truncate sm:inline">
                  {session?.user?.name ?? "Operator"}
                </span>
              </Button>
            }
          />
          <DropdownMenuContent align="end" className="w-56">
            <DropdownMenuGroup>
              <DropdownMenuLabel className="font-normal">
                <div className="flex flex-col space-y-0.5">
                  <p className="text-xs font-medium text-foreground">
                    {session?.user?.name ?? "Operator"}
                  </p>
                  <p className="truncate font-mono text-[11px] text-muted-foreground">
                    {session?.user?.email ?? "No active email"}
                  </p>
                </div>
              </DropdownMenuLabel>
            </DropdownMenuGroup>
            <DropdownMenuSeparator />
            <DropdownMenuItem render={<Link href="/settings" />}>
              <ShieldCheck className="size-3.5" aria-hidden="true" />
              <span>Sessions &amp; Settings</span>
            </DropdownMenuItem>
            <DropdownMenuSeparator />
            <DropdownMenuItem
              variant="destructive"
              onClick={() => void handleSignOut()}
            >
              <LogOut className="size-3.5" aria-hidden="true" />
              <span>Sign out</span>
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>
    </header>
  );
}
