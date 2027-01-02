"use client";
import { Pause, Play, RotateCcw, SkipForward } from "lucide-react";

import { cn } from "@/lib/cn";
import { SPEEDS, type Replay } from "@/lib/replay";

export function ReplayControls({ replay, label, className }: { replay: Replay; label?: string; className?: string }) {
  return (
    <div className={cn("flex flex-wrap items-center gap-3", className)}>
      <div className="flex items-center gap-1">
        <button type="button" onClick={replay.toggle} aria-label={replay.playing ? "Pause" : "Play"}
          className="grid size-9 place-items-center rounded-full bg-signal text-ink-950 shadow-[0_0_24px_-4px] shadow-signal/60 transition hover:scale-105 active:scale-95">
          {replay.playing ? <Pause className="size-4" fill="currentColor" /> : <Play className="size-4 translate-x-px" fill="currentColor" />}
        </button>
        <button type="button" onClick={replay.restart} aria-label="Restart" className="grid size-8 place-items-center rounded-full text-mist-400 transition hover:bg-white/5 hover:text-mist-100">
          <RotateCcw className="size-3.5" />
        </button>
        <button type="button" onClick={replay.skipToEnd} aria-label="Skip to the end" className="grid size-8 place-items-center rounded-full text-mist-400 transition hover:bg-white/5 hover:text-mist-100">
          <SkipForward className="size-3.5" />
        </button>
      </div>
      <div className="flex rounded-full border border-white/10 bg-white/[0.03] p-0.5">
        {SPEEDS.map((s) => (
          <button key={s} type="button" onClick={() => replay.setSpeed(s)}
            className={cn("rounded-full px-2.5 py-1 font-mono text-[11px] transition", replay.speed === s ? "bg-white/10 text-mist-100" : "text-mist-400 hover:text-mist-100")}>
            {s}×
          </button>
        ))}
      </div>
      <button
        type="button"
        aria-label="Seek"
        onClick={(e) => { const r = e.currentTarget.getBoundingClientRect(); replay.seek((e.clientX - r.left) / r.width); }}
        className="group relative h-6 min-w-40 flex-1 cursor-pointer"
      >
        <span className="absolute inset-x-0 top-1/2 h-1 -translate-y-1/2 rounded-full bg-white/[0.08]" />
        <span className="absolute left-0 top-1/2 h-1 -translate-y-1/2 rounded-full bg-gradient-to-r from-signal-deep to-signal transition-[width] duration-150" style={{ width: `${replay.progress * 100}%` }} />
        <span className="absolute top-1/2 size-3 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-signal bg-ink-950 opacity-0 transition-opacity group-hover:opacity-100" style={{ left: `${replay.progress * 100}%` }} />
      </button>
      <span className="font-mono text-[11px] tabular-nums text-mist-400">event {replay.index}/{replay.total}</span>
      {label && <span className="w-full text-[11.5px] text-mist-400 sm:w-auto">{label}</span>}
    </div>
  );
}
