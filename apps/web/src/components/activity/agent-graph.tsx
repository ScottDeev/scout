"use client";
/**
 * The LangGraph workflow, live: the running node pulses, finished nodes light up, the coverage loop shows its
 * round (PRD §4.8). Built with React Flow; non-interactive, it's a diagram that moves.
 */
import { Handle, Position, ReactFlow, type Edge, type Node, type NodeHandle, type NodeProps } from "@xyflow/react";
import { Brain, CircleCheck, FileText, ListChecks, PenLine, Search, ShieldCheck, Target } from "lucide-react";
import { motion } from "motion/react";
import { useMemo } from "react";

import { cn } from "@/lib/cn";
import type { NodeName } from "@/lib/events";
import type { NodeStatus, RunState } from "@/lib/reducer";

type StepData = {
  label: string;
  sub: string;
  icon: React.ComponentType<{ className?: string }>;
  status: NodeStatus;
  accent: "signal" | "violet";
  dots?: ("pending" | "running" | "done" | "error")[];
};

function StepNode({ data }: NodeProps<Node<StepData>>) {
  const Icon = data.icon;
  const active = data.status === "active";
  const done = data.status === "done";
  return (
    <div
      className={cn(
        "relative h-full w-full rounded-xl border px-3 py-2.5 transition-colors duration-500",
        active && (data.accent === "violet" ? "animate-pulse-ring border-violet/60 bg-violet/10" : "animate-pulse-ring border-signal/60 bg-signal/10"),
        done && "border-signal/25 bg-ink-850",
        !active && !done && "border-white/8 bg-ink-900/80",
      )}
    >
      <Handle type="target" position={Position.Left} />
      <Handle type="source" position={Position.Right} />
      <Handle id="top-out" type="source" position={Position.Top} />
      <Handle id="top-in" type="target" position={Position.Top} />
      <div className="flex items-center gap-2">
        <span
          className={cn(
            "grid size-6 place-items-center rounded-md border transition-colors duration-500",
            active ? (data.accent === "violet" ? "border-violet/40 text-violet" : "border-signal/40 text-signal") : done ? "border-signal/20 text-signal/80" : "border-white/10 text-mist-400",
          )}
        >
          {done ? <CircleCheck className="size-3.5" /> : <Icon className="size-3.5" />}
        </span>
        <span className={cn("text-[13px] font-medium", active || done ? "text-mist-100" : "text-mist-400")}>{data.label}</span>
      </div>
      <div className="mt-1 truncate font-mono text-[10px] text-mist-400">{data.sub}</div>
      {data.dots && data.dots.length > 0 && (
        <div className="mt-1.5 flex gap-1">
          {data.dots.map((d, i) => (
            <motion.span
              key={i}
              layout
              className={cn(
                "h-1 flex-1 rounded-full",
                d === "running" && "bg-signal",
                d === "done" && "bg-signal/40",
                d === "error" && "bg-failed",
                d === "pending" && "bg-white/10",
              )}
              animate={d === "running" ? { opacity: [0.4, 1, 0.4] } : { opacity: 1 }}
              transition={d === "running" ? { duration: 1.2, repeat: Infinity } : { duration: 0.3 }}
            />
          ))}
        </div>
      )}
    </div>
  );
}

function EndNode({ data }: NodeProps<Node<{ label: string; icon: React.ComponentType<{ className?: string }>; lit: boolean }>>) {
  const Icon = data.icon;
  return (
    <div className={cn("flex h-full w-full items-center justify-center gap-1.5 rounded-full border px-3 py-1.5 text-[11px] font-medium transition-colors duration-500",
      data.lit ? "border-verified/40 bg-verified/10 text-verified" : "border-white/10 bg-ink-900 text-mist-400")}>
      <Handle type="target" position={Position.Left} />
      <Handle type="source" position={Position.Right} />
      <Icon className="size-3" />
      {data.label}
    </div>
  );
}

const nodeTypes = { step: StepNode, end: EndNode };

/** Handle positions given up front, so edges draw without React Flow measuring the DOM (a static diagram). */
function handles(w: number, h: number, top: boolean): NodeHandle[] {
  const list: NodeHandle[] = [
    { id: null, type: "target", position: Position.Left, x: 0, y: h / 2, width: 1, height: 1 },
    { id: null, type: "source", position: Position.Right, x: w - 1, y: h / 2, width: 1, height: 1 },
  ];
  if (top) list.push(
    { id: "top-out", type: "source", position: Position.Top, x: w / 2 + 20, y: 0, width: 1, height: 1 },
    { id: "top-in", type: "target", position: Position.Top, x: w / 2 - 20, y: 0, width: 1, height: 1 },
  );
  return list;
}
const X = 185;

export function AgentGraph({ state, className }: { state: RunState; className?: string }) {
  const { nodes, edges } = useMemo(() => build(state), [state]);
  return (
    <div className={cn("h-[190px] w-full", className)}>
      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        fitView
        fitViewOptions={{ padding: 0.12 }}
        nodesDraggable={false}
        nodesConnectable={false}
        elementsSelectable={false}
        panOnDrag={false}
        zoomOnScroll={false}
        zoomOnPinch={false}
        zoomOnDoubleClick={false}
        preventScrolling={false}
        proOptions={{ hideAttribution: true }}
      />
    </div>
  );
}

function build(state: RunState): { nodes: Node[]; edges: Edge[] } {
  const s = (n: NodeName) => state.nodes[n].status;
  const q = state.questions;
  const running = q.filter((x) => x.status === "running").length;
  const sub = {
    plan: q.length ? `${q.length} questions` : "split the objective",
    research: q.length ? (running ? `${running} in parallel · round ${state.round}` : `${q.length} agents · ${state.round + 1} round${state.round ? "s" : ""}`) : "parallel agents",
    assess: state.assessments.length ? `${state.assessments.length} check${state.assessments.length > 1 ? "s" : ""} · ${state.conflicts.length} conflict${state.conflicts.length === 1 ? "" : "s"}` : "enough evidence?",
    write: state.report.status === "none" ? "verified evidence only" : state.report.words ? `${state.report.words} words` : "streaming…",
    verify: state.quality ? `${state.report.citations ?? 0} citations ✓` : "check citations",
  };
  const started = state.status !== "idle" && state.status !== "queued";
  const finished = state.status === "completed";
  const y = 40;
  const nodes: Node[] = [
    { id: "start", type: "end", position: { x: 0, y: y + 22 }, width: 96, height: 28, handles: handles(96, 28, false), data: { label: "objective", icon: Target, lit: started } },
    step("plan", "Plan", Brain, 110, "violet"),
    step("research", "Research", Search, 110 + X, "signal", q.map((x) => x.status)),
    step("assess", "Assess", ListChecks, 110 + 2 * X, "signal"),
    step("write", "Write", PenLine, 110 + 3 * X, "violet"),
    step("verify", "Verify", ShieldCheck, 110 + 4 * X, "signal"),
    { id: "end", type: "end", position: { x: 110 + 5 * X - 10, y: y + 22 }, width: 86, height: 28, handles: handles(86, 28, false), data: { label: "report", icon: FileText, lit: finished } },
  ];
  function step(id: NodeName, label: string, icon: StepData["icon"], x: number, accent: StepData["accent"], dots?: StepData["dots"]): Node {
    // Fixed sizes: React Flow keeps a node hidden until it knows its size, and a static diagram doesn't need measuring.
    return { id, type: "step", position: { x, y }, width: 150, height: 72, handles: handles(150, 72, true), data: { label, sub: sub[id as keyof typeof sub], icon, status: s(id), accent, dots } };
  }
  const edge = (from: string, to: string, live: boolean, done: boolean, extra: Partial<Edge> = {}): Edge => ({
    id: `${from}-${to}${extra.sourceHandle ?? ""}`, source: from, target: to, animated: live,
    className: live ? "live" : done ? "done" : "", type: "smoothstep", ...extra,
  });
  const loops = state.round;
  const edges: Edge[] = [
    edge("start", "plan", s("plan") === "active", started),
    edge("plan", "research", s("research") === "active" && state.round === 0, s("research") !== "waiting"),
    edge("research", "assess", s("assess") === "active", s("assess") !== "waiting"),
    edge("assess", "research", s("research") === "active" && state.round > 0, loops > 0, {
      sourceHandle: "top-out", targetHandle: "top-in", label: loops > 0 ? `↺ round ${loops}` : "↺ if gaps",
      pathOptions: { offset: 34, borderRadius: 14 },
    } as Partial<Edge>),
    edge("assess", "write", s("write") === "active", s("write") !== "waiting"),
    edge("write", "verify", s("verify") === "active", s("verify") !== "waiting"),
    edge("verify", "end", false, finished),
  ];
  return { nodes, edges };
}
