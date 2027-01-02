"use client";
import { AnimatePresence, motion } from "motion/react";

import { Badge, LiveDot } from "@/components/ui/primitives";
import { AnimatedNumber } from "@/components/ui/animated-number";
import { formatSeconds } from "@/lib/cn";
import { elapsedSeconds, type RunState } from "@/lib/reducer";
import { narrate } from "./narration";

const STATUS = {
  idle: { label: "queued", tone: "neutral" },
  queued: { label: "queued", tone: "neutral" },
  running: { label: "running", tone: "signal" },
  awaiting_review: { label: "needs review", tone: "violet" },
  completed: { label: "completed", tone: "verified" },
  failed: { label: "failed", tone: "failed" },
  cancelled: { label: "cancelled", tone: "neutral" },
} as const;

export function RunHeader({ state, source, compact = false }: { state: RunState; source?: string; compact?: boolean }) {
  const status = STATUS[state.status];
  const { title, detail } = narrate(state);
  const live = state.status === "running";
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={status.tone}>
          {live && <LiveDot className="mr-0.5 size-1.5" />}
          {status.label}
        </Badge>
        <Badge>{state.depth}</Badge>
        {source && <Badge tone={source === "live web" ? "signal" : "neutral"}>{source}</Badge>}
        <span className="ml-auto font-mono text-xs text-mist-400 tabular-nums">
          <AnimatedNumber value={elapsedSeconds(state)} format={formatSeconds} />
        </span>
      </div>
      {!compact && (
        <h1 className="font-display text-3xl leading-tight tracking-tight text-mist-100 sm:text-4xl">
          {state.objective || "…"}
        </h1>
      )}
      <AnimatePresence mode="wait" initial={false}>
        <motion.div
          key={title}
          initial={{ opacity: 0, y: 6 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: -6 }}
          transition={{ duration: 0.25 }}
          className="flex flex-col gap-0.5"
        >
          <span className="text-sm font-medium text-mist-100">{title}</span>
          <span className="text-[13px] text-mist-400">{detail}</span>
        </motion.div>
      </AnimatePresence>
    </div>
  );
}
