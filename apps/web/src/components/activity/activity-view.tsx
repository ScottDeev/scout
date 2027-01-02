"use client";
/** The live activity view (PRD §4.8), the centrepiece. The same component renders a live run and a replay. */
import { Activity, FileText, Gauge, Globe, Quote, Workflow } from "lucide-react";
import { motion } from "motion/react";

import { Panel, PanelHeader } from "@/components/ui/primitives";
import { cn } from "@/lib/cn";
import type { Citation } from "@/lib/events";
import { verifiedCount, type RunState } from "@/lib/reducer";
import { AgentGraph } from "./agent-graph";
import { BudgetGauges } from "./budget-gauges";
import { EvidenceBoard } from "./evidence-board";
import { QuestionLanes } from "./question-lanes";
import { QualityStrip, ReportActions, ReportView } from "./report-view";
import { RunHeader } from "./run-header";
import { SourceFeed } from "./source-feed";
import { TracePanel } from "./trace-panel";

const rise = (i: number) => ({ initial: { opacity: 0, y: 16 }, animate: { opacity: 1, y: 0 }, transition: { delay: 0.05 * i, duration: 0.5, ease: [0.2, 0.8, 0.2, 1] as const } });

export function ActivityView({ state, source, final, controls }: {
  state: RunState; source?: string; final?: { markdown: string; citations: Citation[] }; controls?: React.ReactNode;
}) {
  const ok = state.sources.filter((s) => s.status === "ok").length;
  return (
    <div className="flex flex-col gap-4">
      <motion.div {...rise(0)}><RunHeader state={state} source={source} /></motion.div>
      {controls && <motion.div {...rise(1)}>{controls}</motion.div>}

      <motion.div {...rise(2)}>
        <Panel>
          <PanelHeader icon={<Workflow className="size-3.5" />} title="Agent graph" meta="LangGraph · checkpointed after every step" />
          <div className="scrollbar-thin overflow-x-auto"><AgentGraph state={state} className="min-w-[760px] px-2" /></div>
        </Panel>
      </motion.div>

      <div className="grid gap-4 lg:grid-cols-12">
        <motion.div {...rise(3)} className="lg:col-span-8">
          <Panel className="h-full">
            <PanelHeader icon={<Activity className="size-3.5" />} title="Research agents" meta={`${state.questions.length || "–"} questions in parallel`} />
            <div className="p-3"><QuestionLanes state={state} /></div>
          </Panel>
        </motion.div>
        <motion.div {...rise(4)} className="flex flex-col gap-4 lg:col-span-4">
          <Panel>
            <PanelHeader icon={<Gauge className="size-3.5" />} title="Budget" meta="hard limits, enforced in code" />
            <BudgetGauges state={state} />
          </Panel>
          <Panel className="flex min-h-0 flex-1 flex-col">
            <PanelHeader icon={<Globe className="size-3.5" />} title="Sources" meta={`${ok} read · ${state.sources.length - ok} failed`} />
            <div className="scrollbar-thin max-h-[360px] overflow-y-auto"><SourceFeed state={state} limit={12} /></div>
          </Panel>
        </motion.div>
      </div>

      <div className="grid gap-4 lg:grid-cols-12">
        <motion.div {...rise(5)} className="lg:col-span-7">
          <Panel className="h-full">
            <PanelHeader icon={<Quote className="size-3.5" />} title="Evidence" meta={`${verifiedCount(state)}/${state.evidence.length} quotes verified on the page`} />
            <div className="scrollbar-thin max-h-[520px] overflow-y-auto"><EvidenceBoard state={state} limit={20} /></div>
          </Panel>
        </motion.div>
        <motion.div {...rise(6)} className="lg:col-span-5">
          <Panel className="h-full">
            <PanelHeader icon={<Activity className="size-3.5" />} title="Trace" meta={`${state.calls.length} model calls · $0.00 on free tiers`} />
            <div className="scrollbar-thin max-h-[520px] overflow-y-auto"><TracePanel state={state} limit={60} /></div>
          </Panel>
        </motion.div>
      </div>

      <motion.div {...rise(7)}>
        <Panel>
          <PanelHeader
            icon={<FileText className="size-3.5" />}
            title="Report"
            meta={state.report.status === "ready" && final ? <ReportActions markdown={final.markdown} filename="scout-report.md" /> : state.report.status === "streaming" ? "streaming…" : undefined}
          />
          <div className="flex flex-col gap-4 px-5 py-5 sm:px-8">
            <QualityStrip state={state} />
            <ReportView state={state} final={final} className="max-w-3xl" />
          </div>
        </Panel>
      </motion.div>
    </div>
  );
}

/** The landing page's version: graph, lanes and gauges, auto-playing. */
export function ActivityPreview({ state, className }: { state: RunState; className?: string }) {
  return (
    <div className={cn("flex flex-col gap-3", className)}>
      <div className="px-1"><RunHeader state={state} source="live web" compact /></div>
      <div className="rounded-xl border border-white/[0.06] bg-ink-950/40"><AgentGraph state={state} className="h-[150px]" /></div>
      <div className="grid gap-3 lg:grid-cols-12">
        <QuestionLanes state={state} maxSteps={4} className="lg:col-span-9" />
        <div className="flex flex-col gap-3 lg:col-span-3">
          <div className="rounded-xl border border-white/[0.06] bg-ink-900/40"><BudgetGauges state={state} className="gap-3 p-3 [&_.grid]:grid-cols-1" /></div>
        </div>
      </div>
    </div>
  );
}
