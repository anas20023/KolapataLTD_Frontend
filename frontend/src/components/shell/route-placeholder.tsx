import { EmptyState } from "@/components/ui/state-blocks";

export function ConsoleRoutePlaceholder({
  title,
  phase,
  description,
}: {
  title: string;
  phase: string;
  description: string;
}) {
  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-lg font-semibold tracking-tight">{title}</h1>
        <p className="text-xs text-muted-foreground">Scheduled for {phase}</p>
      </div>
      <EmptyState title={`${title} not wired yet`} description={description} />
    </div>
  );
}
