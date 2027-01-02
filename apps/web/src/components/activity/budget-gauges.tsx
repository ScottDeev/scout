"use client";
/** What the run has spent against its hard limits. The limits live in code; the UI just shows them. */
import { motion } from "motion/react";

import { AnimatedNumber } from "@/components/ui/animated-number";
import { cn, formatSeconds, formatTokens } from "@/lib/cn";
import { budget, elapsedSeconds, type RunState } from "@/lib/reducer";

function Gauge({ label, used, limit, hint }: { label: string; used: number; limit: number; hint?: string }) {
  const pct = limit ? Math.min(used / limit, 1) : 0;
  const full = used >= limit && limit > 0;
  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex items-baseline justify-between text-[12px]">
        <span className="text-mist-300">{label}</span>
        <span className="font-mono text-[11px] tabular-nums text-mist-400">
          <AnimatedNumber value={used} className={full ? "text-conflict" : "text-mist-100"} /> / {limit}
          {hint && <span className="ml-1 text-mist-400/70">{hint}</span>}
        </span>
      </div>
      <div className="h-1.5 overflow-hidden rounded-full bg-white/[0.06]">
        <motion.div
          className={cn("h-full rounded-full", full ? "bg-conflict" : "bg-gradient-to-r from-signal-deep to-signal")}
          initial={false}
          animate={{ width: `${pct * 100}%` }}
          transition={{ type: "spring", stiffness: 120, damping: 20 }}
        />
      </div>
    </div>
  );
}

function Stat({ label, value, format, tone }: { label: string; value: number; format?: (n: number) => string; tone?: string }) {
  return (
    <div className="rounded-lg border border-white/[0.06] bg-ink-900/50 px-3 py-2">
      <div className="text-[10.5px] uppercase tracking-wider text-mist-400">{label}</div>
      <AnimatedNumber value={value} format={format} className={cn("font-mono text-lg tabular-nums text-mist-100", tone)} />
    </div>
  );
}

export function BudgetGauges({ state, className }: { state: RunState; className?: string }) {
  const b = budget(state);
  return (
    <div className={cn("flex flex-col gap-3.5 p-4", className)}>
      <Gauge label="Web searches" used={b.searches.used} limit={b.searches.limit} />
      <Gauge label="Pages read" used={b.pages.used} limit={b.pages.limit} />
      <Gauge label="Follow-up rounds" used={b.rounds.used} limit={b.rounds.limit} />
      <div className="mt-1 grid grid-cols-3 gap-2">
        <Stat label="model calls" value={b.calls} />
        <Stat label="tokens" value={b.tokens} format={formatTokens} />
        <Stat label="elapsed" value={elapsedSeconds(state)} format={formatSeconds} />
      </div>
    </div>
  );
}
