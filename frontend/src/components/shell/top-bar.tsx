"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  Activity,
  Bot,
  LogOut,
  Menu,
  Moon,
  PowerOff,
  ShieldCheck,
  Sun,
  User,
} from "lucide-react";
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
import { authClient, useSession } from "@/lib/auth-client";
import { formatBstTime } from "@/lib/format";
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
  const { data: session } = useSession();
  const theme = useUiStore((s) => s.theme);
  const toggleTheme = useUiStore((s) => s.toggleTheme);
  const setMobileNavOpen = useUiStore((s) => s.setMobileNavOpen);

  const isMockMode = process.env.NEXT_PUBLIC_MOCK_MODE === "true";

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
            className="size-1.5 rounded-full bg-status-info"
          />
          {isMockMode ? "MODE: MOCK" : "MODE: LOCAL"}
        </Badge>

        <div className="hidden items-center gap-2 md:flex">
          <Badge variant="secondary" className="gap-1.5 text-[11px] font-normal">
            <Bot className="size-3" aria-hidden="true" />
            <span>Autonomy: Supervised</span>
          </Badge>

          <Badge
            variant="outline"
            className="gap-1.5 border-status-verified/40 text-[11px] font-normal text-foreground"
          >
            <PowerOff className="size-3 text-status-verified" aria-hidden="true" />
            <span>Kill Switch: Ready</span>
          </Badge>
        </div>
      </div>

      <div className="flex shrink-0 items-center gap-2 sm:gap-3">
        <Tooltip>
          <TooltipTrigger
            render={
              <div className="hidden items-center gap-1.5 rounded-md border border-border px-2 py-1 text-[11px] text-muted-foreground sm:flex">
                <Activity className="size-3 text-status-review" aria-hidden="true" />
                <span>API: Unbound</span>
              </div>
            }
          />
          <TooltipContent>
            Backend API client will bind in Phase 02
          </TooltipContent>
        </Tooltip>

        <BstClock />

        <Tooltip>
          <TooltipTrigger
            render={
              <Button
                type="button"
                variant="outline"
                size="icon-sm"
                onClick={toggleTheme}
                aria-label={
                  theme === "dark" ? "Switch to light theme" : "Switch to dark theme"
                }
              >
                {theme === "dark" ? (
                  <Sun className="size-3.5" aria-hidden="true" />
                ) : (
                  <Moon className="size-3.5" aria-hidden="true" />
                )}
              </Button>
            }
          />
          <TooltipContent>
            {theme === "dark" ? "Light theme" : "Dark theme"}
          </TooltipContent>
        </Tooltip>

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
