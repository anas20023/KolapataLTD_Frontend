import Link from "next/link";

export default function AuthLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <div className="flex min-h-screen flex-col justify-between bg-background px-4 py-8 text-foreground sm:px-6">
      <header className="mx-auto flex w-full max-w-md items-center justify-between">
        <Link
          href="/login"
          className="flex items-center gap-2 font-mono text-xs font-semibold tracking-tight text-foreground"
        >
          <span
            aria-hidden="true"
            className="inline-block size-2 rounded-xs bg-status-info"
          />
          <span>CHA-BAGAN OPS AI</span>
        </Link>
        <span className="font-mono text-[11px] text-muted-foreground">
          Kolapata Pay SRE
        </span>
      </header>

      <main className="mx-auto my-8 w-full max-w-md">{children}</main>

      <footer className="mx-auto w-full max-w-md text-center text-[11px] text-muted-foreground">
        Better Auth · PostgreSQL · Prisma ORM
      </footer>
    </div>
  );
}
