"use client";

import { useState } from "react";
import {
  Background,
  BackgroundVariant,
  BaseEdge,
  Controls,
  EdgeLabelRenderer,
  Handle,
  MarkerType,
  MiniMap,
  Position,
  ReactFlow,
  getSmoothStepPath,
  type Edge,
  type EdgeProps,
  type Node,
  type NodeProps,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import {
  Activity,
  AlertOctagon,
  AlertTriangle,
  CheckCircle2,
  GitBranch,
  Pause,
  Play,
  Sparkles,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { ErrorState, LoadingState } from "@/components/ui/state-blocks";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { useServicesQuery, useTopologyQuery } from "@/features/console/queries";
import { DataSourceBanner } from "@/features/shared/data-source-banner";
import { formatPercent } from "@/lib/format";
import { useUiStore } from "@/stores/ui";
import type { ServiceDto, TopologyEdgeDto, TopologyNodeDto } from "@/types/api";

interface ServiceNodeData extends Record<string, unknown> {
  node: TopologyNodeDto;
  service?: ServiceDto;
  isSelected: boolean;
  isIncidentHighlighted: boolean;
  isDimmed: boolean;
}

interface TrafficEdgeData extends Record<string, unknown> {
  edge: TopologyEdgeDto;
  isOffEdge: boolean;
  isIncidentEdge: boolean;
  animateFlow: boolean;
  isDimmed: boolean;
}

const NODE_POSITIONS: Record<string, { x: number; y: number }> = {
  "gateway-edge": { x: 40, y: 180 },
  "payments-api": { x: 330, y: 180 },
  "ledger-service": { x: 640, y: 50 },
  "kyc-service": { x: 640, y: 190 },
  "fx-rates-service": { x: 640, y: 330 },
  "settlement-service": { x: 960, y: 50 },
  "notification-service": { x: 960, y: 190 },
  "fx-rates-cache": { x: 960, y: 330 },
};

function ServiceNode({ data }: NodeProps<Node<ServiceNodeData>>) {
  const { node, service, isSelected, isIncidentHighlighted, isDimmed } = data;
  const isOffEdge = node.tier === "off-edge";

  const statusConfig = {
    critical: {
      border: "border-status-critical/70",
      badge: "border-status-critical/50 bg-status-critical/10 text-status-critical",
      dot: "bg-status-critical",
      Icon: AlertOctagon,
      label: "critical",
    },
    degraded: {
      border: "border-status-review/70",
      badge: "border-status-review/50 bg-status-review/10 text-status-review",
      dot: "bg-status-review",
      Icon: AlertTriangle,
      label: "degraded",
    },
    healthy: {
      border: "border-border",
      badge: "border-status-verified/40 bg-status-verified/10 text-status-verified",
      dot: "bg-status-verified",
      Icon: CheckCircle2,
      label: "healthy",
    },
    unknown: {
      border: "border-border",
      badge: "border-border bg-muted/40 text-muted-foreground",
      dot: "bg-muted-foreground",
      Icon: Activity,
      label: "unknown",
    },
  }[node.status];

  const StatusIcon = statusConfig.Icon;

  return (
    <div
      className={`min-w-[210px] rounded-lg border bg-card px-3 py-2.5 text-card-foreground shadow-sm transition-all duration-200 ${
        statusConfig.border
      } ${
        isOffEdge ? "border-dashed bg-muted/40" : ""
      } ${
        isSelected
          ? "ring-2 ring-primary ring-offset-2 ring-offset-background"
          : isIncidentHighlighted
            ? "ring-1 ring-status-critical/60"
            : ""
      } ${isDimmed ? "opacity-40" : "opacity-100"}`}
    >
      <Handle
        type="target"
        position={Position.Left}
        className="!size-2 !border-border !bg-muted-foreground"
      />

      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-1.5">
          <span className="relative flex size-2">
            {node.status !== "healthy" ? (
              <span
                className={`absolute inline-flex h-full w-full animate-ping rounded-full opacity-75 ${statusConfig.dot}`}
              />
            ) : null}
            <span className={`relative inline-flex size-2 rounded-full ${statusConfig.dot}`} />
          </span>
          <span className="font-mono text-xs font-semibold">{node.label}</span>
        </div>

        <Badge variant="outline" className="font-mono text-[9px] uppercase">
          {node.tier}
        </Badge>
      </div>

      <div className="mt-2 flex items-center justify-between gap-2 border-t border-border/70 pt-2 text-[11px]">
        <Badge variant="outline" className={`gap-1 font-mono text-[10px] ${statusConfig.badge}`}>
          <StatusIcon className="size-2.5" aria-hidden="true" />
          {statusConfig.label}
        </Badge>

        <div className="font-mono text-[11px] text-muted-foreground tabular-nums">
          <span>{node.rps !== null ? `${node.rps} rps` : "— rps"}</span>
          <span className="mx-1">·</span>
          <span>{isOffEdge ? "N/A" : formatPercent(node.error_rate, 1)}</span>
        </div>
      </div>

      {service ? (
        <div className="mt-1 flex items-center justify-between font-mono text-[10px] text-muted-foreground">
          <span>{service.owner}</span>
          <span>
            {service.replicas_ready !== null && service.replicas_desired !== null
              ? `${service.replicas_ready}/${service.replicas_desired} pods`
              : service.tier}
          </span>
        </div>
      ) : null}

      <Handle
        type="source"
        position={Position.Right}
        className="!size-2 !border-border !bg-muted-foreground"
      />
    </div>
  );
}

function AnimatedTrafficEdge({
  id,
  sourceX,
  sourceY,
  targetX,
  targetY,
  sourcePosition,
  targetPosition,
  markerEnd,
  data,
}: EdgeProps<Edge<TrafficEdgeData>>) {
  const [edgePath, labelX, labelY] = getSmoothStepPath({
    sourceX,
    sourceY,
    sourcePosition,
    targetX,
    targetY,
    targetPosition,
    borderRadius: 12,
  });

  const edge = data?.edge;
  const isIncidentEdge = Boolean(data?.isIncidentEdge);
  const isOffEdge = Boolean(data?.isOffEdge);
  const animateFlow = Boolean(data?.animateFlow);
  const isDimmed = Boolean(data?.isDimmed);

  const strokeColor = edge?.note
    ? "var(--status-critical)"
    : isIncidentEdge
      ? "var(--status-review)"
      : isOffEdge
        ? "var(--muted-foreground)"
        : "var(--status-info)";

  const pulseDuration =
    edge && edge.rps !== null && edge.rps >= 90
      ? "1.4s"
      : edge && edge.rps !== null && edge.rps >= 40
        ? "2.1s"
        : "3s";

  return (
    <>
      <BaseEdge
        id={id}
        path={edgePath}
        markerEnd={markerEnd}
        style={{
          stroke: strokeColor,
          strokeWidth: edge?.note || isIncidentEdge ? 2.4 : 1.6,
          strokeDasharray: isOffEdge ? "5 5" : animateFlow ? "6 4" : undefined,
          opacity: isDimmed ? 0.22 : isOffEdge ? 0.65 : 0.9,
          animation: animateFlow && !isOffEdge ? "topology-dash 1.2s linear infinite" : undefined,
        }}
      />

      {animateFlow && !isDimmed ? (
        <circle r={edge?.note ? 3.5 : 2.5} fill={strokeColor} opacity={0.95}>
          <animateMotion dur={pulseDuration} repeatCount="indefinite" path={edgePath} />
        </circle>
      ) : null}

      {edge ? (
        <EdgeLabelRenderer>
          <div
            style={{
              position: "absolute",
              transform: `translate(-50%, -50%) translate(${labelX}px, ${labelY}px)`,
              pointerEvents: "all",
            }}
            className={`rounded border px-1.5 py-0.5 font-mono text-[10px] shadow-xs transition-opacity ${
              edge.note
                ? "border-status-critical/60 bg-card text-status-critical"
                : "border-border bg-card/95 text-muted-foreground"
            } ${isDimmed ? "opacity-30" : "opacity-100"}`}
          >
            {edge.rps !== null ? `${edge.rps} rps` : edge.protocol}
            {edge.note ? ` · ${edge.note}` : ""}
          </div>
        </EdgeLabelRenderer>
      ) : null}
    </>
  );
}

const nodeTypes = { serviceNode: ServiceNode };
const edgeTypes = { trafficEdge: AnimatedTrafficEdge };

export function TopologyGraphView() {
  const topologyQuery = useTopologyQuery();
  const servicesQuery = useServicesQuery();
  const theme = useUiStore((s) => s.theme);

  const [selectedNodeId, setSelectedNodeId] = useState<string>("");
  const [highlightIncidentPath, setHighlightIncidentPath] = useState<boolean>(true);
  const [animateFlow, setAnimateFlow] = useState<boolean>(true);

  if (topologyQuery.isLoading) {
    return <LoadingState label="Loading service topology..." rows={5} />;
  }

  if (topologyQuery.error && !topologyQuery.data) {
    return (
      <ErrorState
        title="Unable to load topology"
        message={
          topologyQuery.error instanceof Error
            ? topologyQuery.error.message
            : "Backend unavailable"
        }
        onRetry={() => void topologyQuery.refetch()}
      />
    );
  }

  const rawNodes = topologyQuery.data?.nodes ?? [];
  const rawEdges = topologyQuery.data?.edges ?? [];
  const servicesById = new Map((servicesQuery.data?.items ?? []).map((s) => [s.id, s]));

  const activeIncidentNodes = new Set(
    rawNodes.filter((n) => n.status !== "healthy").map((n) => n.id)
  );
  const hasActiveDegradation = activeIncidentNodes.size > 0;
  const effectiveSelectedId =
    selectedNodeId || rawNodes.find((n) => n.status !== "healthy")?.id || rawNodes[0]?.id || "";

  const nodes: Node<ServiceNodeData>[] = rawNodes.map((n, index) => {
    const pos = NODE_POSITIONS[n.id] ?? {
      x: 80 + (index % 4) * 280,
      y: 80 + Math.floor(index / 4) * 160,
    };
    const isIncidentHighlighted = highlightIncidentPath && activeIncidentNodes.has(n.id);
    const isDimmed = highlightIncidentPath && hasActiveDegradation && !activeIncidentNodes.has(n.id);

    return {
      id: n.id,
      type: "serviceNode",
      position: pos,
      data: {
        node: n,
        service: servicesById.get(n.id),
        isSelected: effectiveSelectedId === n.id,
        isIncidentHighlighted,
        isDimmed,
      },
    };
  });

  const edges: Edge<TrafficEdgeData>[] = rawEdges.map((e) => {
    const targetNode = rawNodes.find((n) => n.id === e.target);
    const isOffEdge = targetNode?.tier === "off-edge";
    const isIncidentEdge = Boolean(e.note) || (e.status !== undefined && e.status !== "healthy") || activeIncidentNodes.has(e.target);
    const isDimmed = highlightIncidentPath && hasActiveDegradation && !isIncidentEdge;

    return {
      id: e.id,
      source: e.source,
      target: e.target,
      type: "trafficEdge",
      markerEnd: {
        type: MarkerType.ArrowClosed,
        width: 14,
        height: 14,
        color: e.note
          ? "var(--status-critical)"
          : isIncidentEdge
            ? "var(--status-review)"
            : isOffEdge
              ? "var(--muted-foreground)"
              : "var(--status-info)",
      },
      data: {
        edge: e,
        isOffEdge,
        isIncidentEdge,
        animateFlow,
        isDimmed,
      },
    };
  });

  const selectedNode = rawNodes.find((n) => n.id === effectiveSelectedId) ?? rawNodes[0];
  const selectedService = selectedNode ? servicesById.get(selectedNode.id) : undefined;

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-lg font-semibold tracking-tight">Service Topology</h1>
          <p className="text-xs text-muted-foreground">
            Interactive Kolapata Pay dependency graph (core edge path vs off-edge services)
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button
            type="button"
            variant={highlightIncidentPath ? "default" : "outline"}
            size="sm"
            onClick={() => setHighlightIncidentPath((prev) => !prev)}
            className="gap-1.5 text-xs"
          >
            <Sparkles className="size-3.5" aria-hidden="true" />
            {highlightIncidentPath ? "Incident Path: On" : "Highlight Incident Path"}
          </Button>

          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => setAnimateFlow((prev) => !prev)}
            className="gap-1.5 text-xs"
          >
            {animateFlow ? (
              <>
                <Pause className="size-3.5" aria-hidden="true" />
                Pause Flow
              </>
            ) : (
              <>
                <Play className="size-3.5" aria-hidden="true" />
                Animate Flow
              </>
            )}
          </Button>
        </div>
      </div>

      <DataSourceBanner
        error={topologyQuery.error}
        hasStaleData={rawNodes.length > 0}
      />

      <div className="grid gap-4 xl:grid-cols-[1fr_320px]">
        <Card className="overflow-hidden">
          <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2 border-b border-border py-3">
            <div className="flex items-center gap-2">
              <GitBranch className="size-4 text-primary" aria-hidden="true" />
              <CardTitle className="text-sm">Live Request &amp; Fault Flow</CardTitle>
            </div>
            <div className="flex flex-wrap items-center gap-2 font-mono text-[10px] text-muted-foreground">
              <span className="inline-flex items-center gap-1">
                <span className="size-2 rounded-full bg-status-critical" /> Critical / 503 UO
              </span>
              <span className="inline-flex items-center gap-1">
                <span className="size-2 rounded-full bg-status-review" /> Degraded caller
              </span>
              <span className="inline-flex items-center gap-1">
                <span className="size-2 rounded-full bg-status-info" /> Core path
              </span>
              <span className="inline-flex items-center gap-1">
                <span className="h-0.5 w-3 border-t border-dashed border-muted-foreground" />{" "}
                Off-edge
              </span>
            </div>
          </CardHeader>

          <div className="h-[460px] w-full bg-background/50">
            <ReactFlow
              nodes={nodes}
              edges={edges}
              nodeTypes={nodeTypes}
              edgeTypes={edgeTypes}
              onNodeClick={(_evt, node) => setSelectedNodeId(node.id)}
              fitView
              fitViewOptions={{ padding: 0.16 }}
              nodesConnectable={false}
              elementsSelectable
            >
              <Background
                variant={BackgroundVariant.Dots}
                gap={18}
                size={1}
                color={theme === "dark" ? "#20293d" : "#cbd5e1"}
              />
              <Controls showInteractive={false} />
              <MiniMap
                pannable
                zoomable
                nodeStrokeWidth={2}
                className="!border !border-border !bg-card"
              />
            </ReactFlow>
          </div>
        </Card>

        <Card>
          <CardHeader>
            <div className="flex items-center justify-between gap-2">
              <CardTitle className="flex items-center gap-2 font-mono text-sm">
                <Activity className="size-4 text-primary" aria-hidden="true" />
                {selectedNode?.label ?? "Select a node"}
              </CardTitle>
              {selectedNode ? (
                <Badge variant="outline" className="font-mono text-[10px]">
                  {selectedNode.status}
                </Badge>
              ) : null}
            </div>
            <CardDescription className="text-xs">
              Click any node in the graph or table below to inspect telemetry and ownership.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            {selectedNode ? (
              <>
                <div className="flex justify-between">
                  <span className="text-muted-foreground">Tier / Edge Member</span>
                  <span className="font-mono">
                    {selectedNode.tier} ({selectedNode.tier === "off-edge" ? "no" : "yes"})
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-muted-foreground">Owner</span>
                  <span className="font-mono">{selectedService?.owner ?? "—"}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-muted-foreground">Pods Ready</span>
                  <span className="font-mono tabular-nums">
                    {selectedService &&
                    selectedService.replicas_ready !== null &&
                    selectedService.replicas_desired !== null
                      ? `${selectedService.replicas_ready}/${selectedService.replicas_desired}`
                      : "—"}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-muted-foreground">Request Rate</span>
                  <span className="font-mono tabular-nums">
                    {selectedNode.rps !== null ? `${selectedNode.rps} rps` : "—"}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-muted-foreground">Edge Error Rate</span>
                  <span className="font-mono tabular-nums">
                    {selectedNode.tier === "off-edge"
                      ? "N/A"
                      : formatPercent(selectedNode.error_rate, 2)}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-muted-foreground">Internal Error Rate</span>
                  <span className="font-mono tabular-nums">
                    {formatPercent(selectedService?.internal_error_rate, 2)}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-muted-foreground">1h Burn / Excluded</span>
                  <span className="font-mono tabular-nums">
                    {selectedService?.burn_1h !== null &&
                    selectedService?.burn_1h !== undefined
                      ? `${selectedService.burn_1h.toFixed(1)}x`
                      : "N/A"}{" "}
                    / {selectedService?.excluded_count ?? 0}
                  </span>
                </div>
              </>
            ) : null}
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">
            Keyboard-Accessible Dependency Edges ({rawEdges.length})
          </CardTitle>
          <CardDescription className="text-xs">
            Text equivalent of the topology graph; select a target service to inspect it above.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Source</TableHead>
                  <TableHead>Target</TableHead>
                  <TableHead>Protocol</TableHead>
                  <TableHead className="text-right">RPS</TableHead>
                  <TableHead>Signal</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {rawEdges.map((e) => (
                  <TableRow key={e.id}>
                    <TableCell className="font-mono text-xs">
                      <button
                        type="button"
                        onClick={() => setSelectedNodeId(e.source)}
                        className="text-left hover:text-primary hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                      >
                        {e.source}
                      </button>
                    </TableCell>
                    <TableCell className="font-mono text-xs">
                      <button
                        type="button"
                        onClick={() => setSelectedNodeId(e.target)}
                        className="text-left font-medium text-primary hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                      >
                        {e.target}
                      </button>
                    </TableCell>
                    <TableCell className="text-xs">{e.protocol}</TableCell>
                    <TableCell className="text-right font-mono text-xs tabular-nums">
                      {e.rps ?? "—"}
                    </TableCell>
                    <TableCell className="font-mono text-xs text-muted-foreground">
                      {e.note || "normal"}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
