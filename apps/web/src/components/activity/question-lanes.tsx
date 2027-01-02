"use client";
/** One lane per research question, running in parallel: each tool call appears as it happens (PRD §4.8). */
import { AlertTriangle, Ban, CircleCheck, FileText, Loader2, Search } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";

import { Badge } from "@/components/ui/primitives";
import { cn } from "@/lib/cn";
import { domainOf, type Question, type RunState, type Step } from "@/lib/reducer";

const COVERAGE = { sufficient: "verified", partial: "conflict", missing: "failed" } as const;

export function QuestionLanes({ state, maxSteps = 6, className }: { state: RunState; maxSteps?: number; className?: string }) {
  if (!state.questions.length) {
    return (
      <div className={cn("grid place-items-center rounded-xl border border-dashed border-white/10 p-8 text-sm text-mist-400", className)}>
        {state.status === "running" ? "Planning the questions…" : "The plan's questions will appear here."}
      </div>
    );
  }
  const cols = Math.min(state.questions.length, 4);
  return (
    <div className={cn("grid gap-3", cols === 2 && "md:grid-cols-2", cols === 3 && "md:grid-cols-3", cols >= 4 && "md:grid-cols-2 xl:grid-cols-4", className)}>
      {state.questions.map((q, i) => (
        <Lane key={q.id} q={q} state={state} index={i} maxSteps={maxSteps} />
      ))}
    </div>
  );
}

function Lane({ q, state, index, maxSteps }: { q: Question; state: RunState; index: number; maxSteps: number }) {
  const evidence = state.evidence.filter((e) => e.questionId === q.id);
  const verified = evidence.filter((e) => e.verdict === "verified").length;
  const running = q.status === "running";
  const steps = q.steps.slice(-maxSteps);
  const hidden = q.steps.length - steps.length;
  return (
    <motion.div
      layout
      initial={{ opacity: 0, y: 14 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ delay: index * 0.08, type: "spring", stiffness: 260, damping: 26 }}
      className={cn(
        "relative flex min-h-[210px] flex-col overflow-hidden rounded-xl border bg-ink-900/70 transition-colors duration-500",
        running ? "border-signal/30" : q.status === "error" ? "border-failed/30" : "border-white/[0.07]",
      )}
    >
      {running && <div className="absolute inset-x-0 top-0 h-px overflow-hidden"><div className="h-px w-full animate-scan bg-gradient-to-r from-transparent via-signal to-transparent" /></div>}
      <div className="flex items-center gap-1.5 px-3 pt-3">
        <Badge tone={running ? "signal" : q.status === "error" ? "failed" : q.status === "done" ? "verified" : "neutral"}>{q.id}</Badge>
        {q.rounds.length > 1 && <Badge tone="violet">{q.rounds.length} rounds</Badge>}
        {q.coverage && <Badge tone={COVERAGE[q.coverage]} className="ml-auto">{q.coverage}</Badge>}
      </div>
      <p className="line-clamp-3 px-3 pt-2 text-[12.5px] leading-5 text-mist-300" title={q.text}>{q.text}</p>
      <div className="mt-2 flex flex-1 flex-col gap-1 px-2 pb-2">
        {hidden > 0 && <div className="px-1 font-mono text-[10px] text-mist-400">+{hidden} earlier</div>}
        <AnimatePresence initial={false}>
          {steps.map((s) => <StepRow key={s.key} step={s} />)}
        </AnimatePresence>
        {running && steps.every((s) => s.status !== "running") && (
          <div className="flex items-center gap-2 px-1.5 py-1 font-mono text-[10.5px] text-mist-400">
            <Loader2 className="size-3 animate-spin text-signal" /> thinking…
          </div>
        )}
      </div>
      <div className="flex items-center justify-between border-t border-white/5 px-3 py-2 font-mono text-[10.5px] text-mist-400">
        <span>{q.steps.length} tool calls</span>
        <span className={verified ? "text-verified" : undefined}>{verified}/{evidence.length} quotes verified</span>
      </div>
    </motion.div>
  );
}

function StepRow({ step }: { step: Step }) {
  const search = step.tool === "web_search";
  const Icon = step.status === "running" ? Loader2 : step.status === "refused" ? Ban : step.status === "failed" ? AlertTriangle : search ? Search : FileText;
  const label = search ? `“${step.target.replace(/^["“”']+|["“”']+$/g, "")}”` : domainOf(step.target) + shortPath(step.target);
  const seconds = step.finishedAt ? (Date.parse(step.finishedAt) - Date.parse(step.startedAt)) / 1000 : null;
  return (
    <motion.div
      layout
      initial={{ opacity: 0, x: -10, height: 0 }}
      animate={{ opacity: 1, x: 0, height: "auto" }}
      exit={{ opacity: 0 }}
      transition={{ type: "spring", stiffness: 380, damping: 32 }}
      className={cn("flex items-center gap-2 rounded-md px-1.5 py-1", step.status === "running" && "bg-signal/[0.06]")}
    >
      <Icon className={cn("size-3 shrink-0",
        step.status === "running" && "animate-spin text-signal",
        step.status === "ok" && (search ? "text-violet" : "text-signal"),
        step.status === "failed" && "text-failed",
        step.status === "refused" && "text-conflict")} />
      <span className="min-w-0 flex-1 truncate font-mono text-[10.5px] text-mist-300" title={step.target}>{label}</span>
      <span className="shrink-0 font-mono text-[10px] text-mist-400">
        {step.status === "running" ? "…" : step.status === "refused" ? "budget" : search ? (step.results?.length ?? 0) + " hits" : step.status === "ok" ? <CircleCheck className="size-3 text-verified" /> : "failed"}
      </span>
      {seconds != null && seconds >= 0.5 && <span className="hidden shrink-0 font-mono text-[10px] text-mist-400/70 2xl:inline">{seconds.toFixed(1)}s</span>}
    </motion.div>
  );
}

function shortPath(url: string): string {
  try {
    const p = new URL(url).pathname;
    return p.length > 1 ? (p.length > 22 ? "/…" + p.slice(-18) : p) : "";
  } catch {
    return "";
  }
}
