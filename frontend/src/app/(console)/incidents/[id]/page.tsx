import { Suspense } from "react";
import { LoadingState } from "@/components/ui/state-blocks";
import { IncidentDetailView } from "@/features/console/incident-detail-view";

async function IncidentDetailLoader({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return <IncidentDetailView id={id} />;
}

export default function IncidentDetailPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  return (
    <Suspense fallback={<LoadingState label="Loading incident detail..." rows={6} />}>
      <IncidentDetailLoader params={params} />
    </Suspense>
  );
}
