"use client";
/** Claims with the exact sentence behind them, marked verified only if code found it on the page. */
import { CircleCheck, CircleHelp, EyeOff, Zap } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";

import { Badge } from "@/components/ui/primitives";
import { cn, } from "@/lib/cn";
import { domainOf, type Evidence, type RunState } from "@/lib/reducer";

const VERDICT = {
  verified: { label: "verified", tone: "verified", icon: CircleCheck },
  quote_not_found: { label: "quote not on page", tone: "failed", icon: CircleHelp },
  page_not_read: { label: "page never read", tone: "conflict", icon: EyeOff },
} as const;

export function ConflictCards({ state }: { state: RunState }) {
  return (
    <AnimatePresence initial={false}>
      {state.conflicts.map((c) => (
        <motion.div
          key={c.at + c.summary}
          initial={{ opacity: 0, scale: 0.96, y: 8 }}
          animate={{ opacity: 1, scale: 1, y: 0, x: [0, -3, 3, -2, 0] }}
          transition={{ duration: 0.5 }}
          className="rounded-xl border border-conflict/25 bg-conflict/[0.06] p-3"
        >
          <div className="flex items-center gap-2 text-[12px] font-medium text-conflict">
            <Zap className="size-3.5" /> Sources disagree
            <span className="ml-auto flex gap-1">{c.evidenceIds.map((id) => <Badge key={id} tone="conflict">{id}</Badge>)}</span>
          </div>
          <p className="mt-1.5 text-[12.5px] leading-5 text-mist-300">{c.summary}</p>
        </motion.div>
      ))}
    </AnimatePresence>
  );
}

export function EvidenceBoard({ state, limit = 6, className }: { state: RunState; limit?: number; className?: string }) {
  const items = [...state.evidence].reverse().slice(0, limit);
  return (
    <div className={cn("flex flex-col gap-2.5 p-3", className)}>
      <ConflictCards state={state} />
      {!items.length && <p className="py-6 text-center text-[13px] text-mist-400">Claims appear here, each with the exact sentence behind it.</p>}
      <AnimatePresence initial={false}>
        {items.map((e) => <EvidenceCard key={e.id} e={e} />)}
      </AnimatePresence>
    </div>
  );
}

function EvidenceCard({ e }: { e: Evidence }) {
  const v = VERDICT[e.verdict as keyof typeof VERDICT] ?? VERDICT.quote_not_found;
  const Icon = v.icon;
  const verified = e.verdict === "verified";
  return (
    <motion.div
      layout
      initial={{ opacity: 0, y: -10 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ type: "spring", stiffness: 300, damping: 28 }}
      className={cn("rounded-xl border bg-ink-900/60 p-3", verified ? "border-white/[0.07]" : "border-white/[0.05] opacity-70")}
    >
      <div className="flex items-center gap-1.5">
        <Badge>{e.id}</Badge>
        <Badge tone={v.tone} className="relative overflow-hidden">
          {verified && <span className="shimmer-line absolute inset-0 animate-shimmer" />}
          <Icon className="relative size-3" /><span className="relative">{v.label}</span>
        </Badge>
        <span className="ml-auto truncate font-mono text-[10px] text-mist-400">{domainOf(e.sourceUrl)}</span>
      </div>
      <p className="mt-2 text-[12.5px] leading-5 text-mist-100">{e.claim}</p>
      {e.quote && (
        <blockquote className={cn("mt-2 border-l-2 pl-2.5 font-mono text-[11px] leading-[1.55] text-mist-400", verified ? "border-verified/50" : "border-white/10 line-through decoration-failed/40")}>
          “{e.quote}”
        </blockquote>
      )}
    </motion.div>
  );
}
