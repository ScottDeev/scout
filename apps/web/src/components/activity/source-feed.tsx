"use client";
/** A card for every page read, sliding in as it happens (PRD §4.8). */
import { Globe, XCircle } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";

import { Badge } from "@/components/ui/primitives";
import { cn, formatTokens } from "@/lib/cn";
import type { RunState } from "@/lib/reducer";

const HUES = ["text-signal bg-signal/10", "text-violet bg-violet/10", "text-verified bg-verified/10", "text-conflict bg-conflict/10", "text-sky-300 bg-sky-300/10"];

function hue(domain: string): string {
  let h = 0;
  for (const c of domain) h = (h * 31 + c.charCodeAt(0)) >>> 0;
  return HUES[h % HUES.length];
}

export function SourceFeed({ state, limit = 8, className }: { state: RunState; limit?: number; className?: string }) {
  const sources = [...state.sources].reverse().slice(0, limit);
  if (!sources.length) return <p className={cn("px-4 py-6 text-center text-[13px] text-mist-400", className)}>Pages appear here as they&apos;re read.</p>;
  return (
    <ul className={cn("flex flex-col gap-2 p-3", className)}>
      <AnimatePresence initial={false}>
        {sources.map((s) => (
          <motion.li
            key={s.url + s.at}
            layout
            initial={{ opacity: 0, x: 24, scale: 0.98 }}
            animate={{ opacity: 1, x: 0, scale: 1 }}
            exit={{ opacity: 0 }}
            transition={{ type: "spring", stiffness: 300, damping: 28 }}
            className="flex items-start gap-2.5 rounded-lg border border-white/[0.06] bg-ink-900/60 p-2.5"
          >
            <span className={cn("grid size-7 shrink-0 place-items-center rounded-md font-mono text-[11px] font-semibold uppercase", s.status === "ok" ? hue(s.domain) : "bg-failed/10 text-failed")}>
              {s.status === "ok" ? s.domain.replace(/^(www|pmc|journals|papers|media)\./, "")[0] : <XCircle className="size-3.5" />}
            </span>
            <div className="min-w-0 flex-1">
              <a href={s.url} target="_blank" rel="noopener noreferrer nofollow" className="line-clamp-2 text-[12px] leading-4 text-mist-100 hover:text-signal">
                {s.title || s.url}
              </a>
              <div className="mt-1 flex flex-wrap items-center gap-1.5 font-mono text-[10px] text-mist-400">
                <Globe className="size-2.5" />{s.domain}
                <Badge className="px-1.5 py-0">{s.questionId}</Badge>
                {s.status === "ok"
                  ? <span>{s.chars ? `${formatTokens(s.chars)} chars` : ""}{s.via && s.via !== "http" ? ` · via ${s.via}` : ""}</span>
                  : <span className="text-failed">{s.reason ?? "failed"}</span>}
              </div>
            </div>
          </motion.li>
        ))}
      </AnimatePresence>
    </ul>
  );
}
