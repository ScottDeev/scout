"use client";
/** Every model call: which model, tokens, latency, failures and fallbacks (PRD §4.8, the observability story). */
import { ArrowRightLeft, CircleAlert } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";

import { Badge } from "@/components/ui/primitives";
import { cn, formatTokens } from "@/lib/cn";
import type { RunState } from "@/lib/reducer";

export function TracePanel({ state, limit = 9, className }: { state: RunState; limit?: number; className?: string }) {
  const calls = [...state.calls].reverse().slice(0, limit);
  const max = Math.max(1, ...state.calls.map((c) => c.seconds));
  if (!calls.length) return <p className={cn("px-4 py-6 text-center text-[13px] text-mist-400", className)}>Model calls appear here.</p>;
  return (
    <div className={cn("flex flex-col", className)}>
      <div className="grid grid-cols-[1fr_auto_auto] gap-x-3 px-4 pt-2 pb-1 font-mono text-[10px] uppercase tracking-wider text-mist-400">
        <span>model</span><span className="text-right">tokens in → out</span><span className="w-20">latency</span>
      </div>
      <ul className="flex flex-col px-2 pb-2">
        <AnimatePresence initial={false}>
          {calls.map((c) => {
            const strong = !/lite|20b/.test(c.model);
            return (
              <motion.li
                key={c.seq}
                layout
                initial={{ opacity: 0, backgroundColor: "rgba(94,234,212,0.08)" }}
                animate={{ opacity: 1, backgroundColor: "rgba(0,0,0,0)" }}
                transition={{ duration: 0.8 }}
                className="grid grid-cols-[1fr_auto_auto] items-center gap-x-3 rounded-md px-2 py-1.5"
              >
                <span className="flex min-w-0 items-center gap-1.5">
                  <span className={cn("size-1.5 shrink-0 rounded-full", c.error ? "bg-failed" : strong ? "bg-violet" : "bg-signal")} />
                  <span className="truncate font-mono text-[11px] text-mist-300">{c.model}</span>
                  {c.fallback && <Badge tone="conflict"><ArrowRightLeft className="size-2.5" />fallback</Badge>}
                  {c.error && <Badge tone="failed" className="max-w-[9rem] truncate" ><CircleAlert className="size-2.5" />{c.error.split(":")[0]}</Badge>}
                </span>
                <span className="text-right font-mono text-[10.5px] tabular-nums text-mist-400">
                  {formatTokens(c.inputTokens)} → {formatTokens(c.outputTokens)}
                </span>
                <span className="flex w-20 items-center gap-1.5">
                  <span className="h-1 flex-1 overflow-hidden rounded-full bg-white/[0.06]">
                    <span className={cn("block h-full rounded-full", c.error ? "bg-failed/70" : "bg-mist-400/60")} style={{ width: `${(c.seconds / max) * 100}%` }} />
                  </span>
                  <span className="w-8 text-right font-mono text-[10px] tabular-nums text-mist-400">{c.seconds.toFixed(1)}s</span>
                </span>
              </motion.li>
            );
          })}
        </AnimatePresence>
      </ul>
    </div>
  );
}
