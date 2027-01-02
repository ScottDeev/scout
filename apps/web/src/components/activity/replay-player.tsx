"use client";
import type { GalleryRun } from "@/lib/events";
import { useReplay } from "@/lib/replay";
import { ActivityPreview, ActivityView } from "./activity-view";
import { ReplayControls } from "./replay-controls";

export function GalleryReplay({ run }: { run: GalleryRun }) {
  const replay = useReplay(run.events, { autoplay: true, speed: 4 });
  const recorded = new Date(run.recorded_at).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
  return (
    <ActivityView
      state={replay.state}
      source={run.source}
      final={run.report}
      controls={<ReplayControls replay={replay} label={`Replay of a real run · ${run.source} · recorded ${recorded}`} />}
    />
  );
}

export function LandingReplay({ run }: { run: GalleryRun }) {
  const replay = useReplay(run.events, { autoplay: true, speed: 4, loop: true });
  return (
    <div className="flex flex-col gap-3">
      <ActivityPreview state={replay.state} />
      <div className="h-0.5 overflow-hidden rounded-full bg-white/[0.06]">
        <div className="h-full bg-gradient-to-r from-signal-deep to-signal transition-[width] duration-300" style={{ width: `${replay.progress * 100}%` }} />
      </div>
    </div>
  );
}
