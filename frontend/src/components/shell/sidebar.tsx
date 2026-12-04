"use client";

import { Suspense } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { cn } from "cn";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Separator } from "@/components/ui/separator";
import {
  Sheet,
  SheetContent,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { useUiStore } from "@/stores/ui";
import { CONSOLE_NAV_ITEMS, type NavItem } from "./nav-items";

const SECTIONS: { key: NavItem["section"]; label: string }[] = [
  { key: "operations", label: "Operations" },
  { key: "governance", label: "Governance" },
  { key: "system", label: "System" },
];

function isRouteActive(pathname: string, href: string): boolean {
  if (href === "/") return pathname === "/";
  return pathname === href || pathname.startsWith(`${href}/`);
}

function SidebarNavList({ onNavigate }: { onNavigate?: () => void }) {
  const pathname = usePathname();

  return (
    <nav aria-label="Console navigation" className="space-y-4 px-3 py-3">
      {SECTIONS.map((section, idx) => {
        const items = CONSOLE_NAV_ITEMS.filter((item) => item.section === section.key);
        return (
          <div key={section.key} className="space-y-1">
            {idx > 0 ? <Separator className="mb-3" /> : null}
            <p className="px-2 text-[11px] font-semibold tracking-wider text-muted-foreground uppercase">
              {section.label}
            </p>
            <ul className="space-y-0.5">
              {items.map((item) => {
                const active = isRouteActive(pathname, item.href);
                const Icon = item.icon;
                return (
                  <li key={item.href}>
                    <Link
                      href={item.href}
                      onClick={onNavigate}
                      aria-current={active ? "page" : undefined}
                      className={cn(
                        "flex items-center gap-2.5 rounded-md border border-transparent px-2.5 py-1.5 text-sm transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                        active
                          ? "border-border bg-accent font-medium text-foreground"
                          : "text-muted-foreground hover:bg-muted/60 hover:text-foreground"
                      )}
                    >
                      <Icon className="size-4 shrink-0" aria-hidden="true" />
                      <span className="truncate">{item.label}</span>
                    </Link>
                  </li>
                );
              })}
            </ul>
          </div>
        );
      })}
    </nav>
  );
}

function SidebarBrand() {
  return (
    <div className="flex h-12 items-center justify-between border-b border-border px-4">
      <Link
        href="/"
        className="flex items-center gap-2 font-mono text-xs font-semibold tracking-tight text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        <span
          aria-hidden="true"
          className="inline-block size-2 rounded-xs bg-status-info"
        />
        <span>CHA-BAGAN OPS AI</span>
      </Link>
    </div>
  );
}

export function DesktopSidebar() {
  return (
    <aside className="hidden w-60 shrink-0 border-r border-border bg-card/60 lg:flex lg:flex-col">
      <SidebarBrand />
      <ScrollArea className="flex-1">
        <Suspense fallback={null}>
          <SidebarNavList />
        </Suspense>
      </ScrollArea>
      <div className="border-t border-border px-4 py-2.5 text-[11px] text-muted-foreground">
        Kolapata Pay SRE Console
      </div>
    </aside>
  );
}

export function MobileSidebarSheet() {
  const open = useUiStore((s) => s.mobileNavOpen);
  const setOpen = useUiStore((s) => s.setMobileNavOpen);

  return (
    <Sheet open={open} onOpenChange={setOpen}>
      <SheetContent side="left" className="w-64 p-0">
        <SheetHeader className="sr-only">
          <SheetTitle>Console Navigation</SheetTitle>
        </SheetHeader>
        <SidebarBrand />
        <ScrollArea className="h-[calc(100vh-3rem)]">
          <Suspense fallback={null}>
            <SidebarNavList onNavigate={() => setOpen(false)} />
          </Suspense>
        </ScrollArea>
      </SheetContent>
    </Sheet>
  );
}
