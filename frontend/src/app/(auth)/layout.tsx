import Link from "next/link";
import { ThemeToggle } from "@/components/shell/theme-toggle";

export default function AuthLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <div className="flex min-h-screen flex-col bg-background text-foreground">
      <header className="border-b border-border/80 bg-card/40 px-4 sm:px-6">
        <div className="mx-auto flex h-12 w-full max-w-5xl items-center justify-between gap-3">
          <Link
            href="/login"
            className="flex items-center gap-2 font-mono text-xs font-semibold tracking-tight text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <span
              aria-hidden="true"
              className="inline-block size-2 rounded-xs bg-status-info"
            />
            <span>CHA-BAGAN OPS AI</span>
          </Link>

          <div className="flex items-center gap-3">
            <span className="hidden font-mono text-[11px] text-muted-foreground sm:inline">
              Kolapata Pay SRE Console
            </span>
            <ThemeToggle />
          </div>
        </div>
      </header>

      <main className="flex flex-1 items-center justify-center px-4 py-10 sm:px-6">
        <div className="w-full max-w-[420px]">{children}</div>
      </main>

      <footer className="border-t border-border/60 px-4 py-3 text-center font-mono text-[11px] text-muted-foreground">
        Better Auth · PostgreSQL · Prisma ORM
      </footer>
    </div>
  );
}
