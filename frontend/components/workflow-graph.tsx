"use client";
import { useEffect, useMemo, useRef, useState } from "react";
import {
  ReactFlow,
  Background,
  Controls,
  Handle,
  Position,
  ReactFlowProvider,
  useReactFlow,
  useNodesInitialized,
  useNodesState,
  useStore,
  type NodeProps,
  type Node,
  type Edge,
} from "@xyflow/react";
import {
  ArrowUpRight,
  Building2,
  CalendarCheck,
  Check,
  CircleHelp,
  CreditCard,
  FileCheck2,
  Focus,
  Gift,
  GitBranch,
  Mic,
  Printer,
  ReceiptText,
  ShieldCheck,
  Shirt,
  Siren,
  Tent,
  Users,
  Utensils,
  Wallet,
} from "lucide-react";
import {
  verdictLabel,
  verdictTone,
  type EventView,
  type Requirement,
  type Task,
} from "./types";
import "@xyflow/react/dist/style.css";
const icons: Record<string, typeof Utensils> = {
  food: Utensils,
  gratuity: CreditCard,
  tax: ReceiptText,
  gift: Gift,
  apparel: Shirt,
  contract: FileCheck2,
  inflatable: Tent,
  structures: Tent,
  performer: Mic,
  printing: Printer,
  police: Siren,
  register: CalendarCheck,
  funding: Wallet,
  org_registration: Users,
  office: Building2,
  advisor: ShieldCheck,
  facts: FileCheck2,
};
type CardData = {
  title: string;
  subtitle: string;
  status: string;
  tone: string;
  label: string;
  kind: string;
  task?: boolean;
  footer?: string;
  onOpen: () => void;
};
type CardNode = Node<CardData>;
const label = (status: string) => status.replaceAll("_", " ");
function Card({ data }: NodeProps<CardNode>) {
  const Icon = icons[data.kind] || GitBranch;
  return (
    <div
      className={`graph-card ${data.kind === "root" ? "root-node" : ""}`}
      role="button"
      tabIndex={0}
      aria-label={data.title}
      onClick={data.onOpen}
      onKeyDown={(ev) => {
        if (ev.key === "Enter" || ev.key === " ") {
          ev.preventDefault();
          data.onOpen();
        }
      }}
    >
      <Handle type="target" position={Position.Top} />
      <div className="graph-card-top">
        <span className={`node-icon ${data.tone}`}>
          <Icon size={15} />
        </span>
        <span className={`status-tag ${data.tone}`}>{data.label}</span>
      </div>
      <strong>{data.title}</strong>
      <p>{data.subtitle}</p>
      {data.kind !== "root" && (
        <div className="node-footer">
          {data.status === "ANSWERED" || data.status === "COMPLETED" ? (
            <Check size={12} />
          ) : (
            <CircleHelp size={12} />
          )}
          <span>
            {data.footer ??
              (data.task ? "Open task & prerequisites" : "Source & next step")}
          </span>
          <ArrowUpRight size={12} />
        </div>
      )}
      <Handle type="source" position={Position.Bottom} />
    </div>
  );
}
const nodeTypes = { card: Card };
const rank: Record<string, number> = {
  NOT_WITH_FUNDS: 0,
  ASK: 1,
  ACTION: 2,
  ANSWERED: 3,
  INFO: 4,
};
const shortDate = (d: string) =>
  new Date(d + "T12:00:00").toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
  });
function officeOf(r: Requirement) {
  const first = r.office.split(/→|·/)[0].trim();
  if (first.startsWith("Your") || first.startsWith("Advisor"))
    return "Your organization";
  const name = first.split(" (")[0].trim();
  return name.startsWith("Procurement")
    ? "Procurement & Contract Services"
    : name;
}
function GraphCanvas({
  event,
  mode,
  onRequirement,
  onTask,
}: {
  event: EventView;
  mode: string;
  onRequirement: (r: Requirement) => void;
  onTask: (task: Task) => void;
}) {
  const { fitView } = useReactFlow();
  const dimensions = useStore((state) => `${state.width}x${state.height}`);
  const initialized = useNodesInitialized();
  const [nodes, setNodes, onNodesChange] = useNodesState<CardNode>([]);
  const previousScope = useRef("");
  const layout = useMemo(() => {
    const workflow = mode === "workflow";
    const feasibility = event.analysis.feasibility;
    const reqs = event.analysis.requirements
      .filter((r) => r.verdict !== "INFO")
      .sort((a, b) => rank[a.verdict] - rank[b.verdict]);
    const rootTask = event.tasks.find((t) => t.key === "facts");
    const edge = (source: string, target: string, tone: string): Edge => ({
      id: `${source}-${target}`,
      source,
      target,
      type: "smoothstep",
      style: {
        stroke:
          tone === "fail"
            ? "#d39a5f"
            : tone === "unknown"
              ? "#8ea3c4"
              : tone === "pass"
                ? "#6e9c4d"
                : "#b8b06a",
        strokeWidth: 1.6,
      },
    });
    const edges: Edge[] = [];
    const nodes: CardNode[] = [
      {
        id: workflow ? String(rootTask?.id) : "event",
        type: "card",
        position: { x: mode === "people" ? 380 : 130, y: 0 },
        data: {
          title: workflow
            ? (rootTask?.title ?? "Confirm the plan")
            : event.name,
          subtitle: workflow
            ? "Start here"
            : `${feasibility.days_until ?? "?"} days away · ${feasibility.offices.length} offices`,
          status: workflow ? (rootTask?.status ?? "DRAFT") : "EVENT",
          tone: workflow
            ? rootTask?.status === "COMPLETED"
              ? "pass"
              : "action"
            : feasibility.status === "NOT_FEASIBLE_AS_PLANNED"
              ? "fail"
              : "action",
          label: workflow
            ? label(rootTask?.status ?? "DRAFT")
            : feasibility.status === "NOT_FEASIBLE_AS_PLANNED"
              ? "NOT FEASIBLE AS PLANNED"
              : "YOUR EVENT",
          kind: "root",
          onOpen: () => rootTask && onTask(rootTask),
        },
      },
    ];
    if (workflow) {
      event.tasks
        .filter((t) => t.key !== "facts")
        .forEach((task, index) => {
          nodes.push({
            id: String(task.id),
            type: "card",
            position: {
              x: (index % 2) * 270,
              y: 125 + Math.floor(index / 2) * 160,
            },
            data: {
              title: task.title,
              subtitle: `${task.office ?? task.owner_role}${task.due_date ? ` · due ${shortDate(task.due_date)}` : ""}`,
              status: task.status,
              tone:
                task.status === "COMPLETED"
                  ? "pass"
                  : task.status === "BLOCKED"
                    ? "conflict"
                    : "action",
              label: label(task.status),
              kind: task.key,
              task: true,
              onOpen: () => onTask(task),
            },
          });
          task.dependencies.forEach((dependency) =>
            edges.push(edge(String(dependency), String(task.id), "pass")),
          );
        });
    } else if (mode === "people") {
      const offices = new Map<string, Requirement[]>();
      reqs.forEach((r) =>
        offices.set(officeOf(r), [...(offices.get(officeOf(r)) ?? []), r]),
      );
      [...offices.entries()].forEach(([office, items], index) => {
        const worst = items[0];
        const id = `office-${index}`;
        const tone = verdictTone[worst.verdict];
        nodes.push({
          id,
          type: "card",
          position: {
            x: (index % 4) * 255,
            y: 150 + Math.floor(index / 4) * 175,
          },
          data: {
            title: office,
            subtitle: items.map((r) => r.title).join(" · "),
            status: worst.verdict,
            tone,
            label: verdictLabel[worst.verdict],
            kind: office === "Your organization" ? "funding" : "office",
            footer: `${items.length} requirement${items.length > 1 ? "s" : ""}`,
            onOpen: () => onRequirement(worst),
          },
        });
        edges.push(edge("event", id, tone));
      });
    } else {
      reqs.forEach((r, index) => {
        const tone = verdictTone[r.verdict];
        nodes.push({
          id: r.id,
          type: "card",
          position: {
            x: (index % 2) * 270,
            y: 125 + Math.floor(index / 2) * 160,
          },
          data: {
            title: r.title,
            subtitle: r.amount
              ? `$${r.amount} · ${officeOf(r)}`
              : r.due_date
                ? `Due ${shortDate(r.due_date)}${r.late ? " · LATE" : ""} · ${officeOf(r)}`
                : officeOf(r),
            status: r.verdict,
            tone: r.late ? "fail" : tone,
            label: r.late ? "PAST DEADLINE" : verdictLabel[r.verdict],
            kind: r.id,
            onOpen: () => onRequirement(r),
          },
        });
        edges.push(edge("event", r.id, tone));
      });
    }
    return {
      nodes,
      edges,
      scope: `${event.id}:${mode}`,
      ids: nodes.map((n) => n.id).join(","),
    };
  }, [event, mode, onRequirement, onTask]);
  useEffect(() => {
    setNodes((current) => {
      const keep = previousScope.current === layout.scope;
      previousScope.current = layout.scope;
      return layout.nodes.map((node) => ({
        ...node,
        position: keep
          ? (current.find((old) => old.id === node.id)?.position ??
            node.position)
          : node.position,
      }));
    });
  }, [layout, setNodes]);
  useEffect(() => {
    if (!initialized) return;
    const timer = setTimeout(() => {
      const reduced = window.matchMedia(
        "(prefers-reduced-motion: reduce)",
      ).matches;
      void fitView({ padding: 0.12, duration: reduced ? 0 : 200 });
    }, 40);
    return () => clearTimeout(timer);
  }, [layout.scope, layout.ids, initialized, fitView, dimensions]);
  return (
    <ReactFlow
      nodes={nodes}
      edges={layout.edges}
      onNodesChange={onNodesChange}
      nodeTypes={nodeTypes}
      fitView
      minZoom={0.3}
      maxZoom={1.5}
      nodesDraggable
      nodesConnectable={false}
      nodesFocusable={false}
      edgesFocusable={false}
      aria-label="Policy workflow graph"
    >
      <Background color="#cad7b6" gap={19} size={1} />
      <Controls showInteractive={false} />
    </ReactFlow>
  );
}
export default function WorkflowGraph({
  event,
  onRequirement,
  onTask,
}: {
  event: EventView;
  onRequirement: (r: Requirement) => void;
  onTask: (task: Task) => void;
}) {
  const [mode, setMode] = useState("people");
  const reqs = event.analysis.requirements.filter((r) => r.verdict !== "INFO");
  return (
    <section className="panel graph-panel" aria-labelledby="graph-title">
      <div className="panel-heading">
        <div>
          <span className="eyebrow">WHO AND WHAT IT TAKES</span>
          <h2 id="graph-title">
            One event, every office{" "}
            <span className="count">
              {event.analysis.feasibility.offices.length}
            </span>
          </h2>
        </div>
        <span className="live-dot">Live</span>
      </div>
      <div className="graph-toolbar">
        <div className="segmented" aria-label="Graph view">
          {[
            { id: "people", title: "Who's involved" },
            { id: "requirements", title: "What it takes" },
            { id: "workflow", title: "Tasks" },
          ].map((item) => (
            <button
              key={item.id}
              aria-pressed={mode === item.id}
              onClick={() => setMode(item.id)}
              className={mode === item.id ? "selected" : ""}
            >
              {item.title}
            </button>
          ))}
        </div>
        <span>
          <Focus size={13} />
          Drag · zoom · explore
        </span>
      </div>
      <div className="graph-canvas">
        <ReactFlowProvider>
          <GraphCanvas
            event={event}
            mode={mode}
            onRequirement={onRequirement}
            onTask={onTask}
          />
        </ReactFlowProvider>
      </div>
      <div className="graph-legend">
        <span>
          <i className="dot fail" />
          Not with these funds
        </span>
        <span>
          <i className="dot unknown" />
          Ask first
        </span>
        <span>
          <i className="dot action" />
          Steps needed
        </span>
        <span>
          <i className="dot pass" />
          Answered
        </span>
      </div>
      <div className="graph-disclaimer">
        <ShieldCheck size={17} />
        <p>
          {reqs.length} requirements, each with a cited source or a recorded
          answer.
          <br />
          <span>Click any card to see the source and the next step.</span>
        </p>
      </div>
    </section>
  );
}
