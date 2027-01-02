import { Badge, LiveDot, type Tone } from "@/components/ui/primitives";
import type { ServerStatus } from "@/lib/api";

const LABEL: Record<ServerStatus, { label: string; tone: Tone; live?: boolean }> = {
  queued: { label: "queued", tone: "neutral" },
  planning: { label: "planning", tone: "violet", live: true },
  awaiting_review: { label: "needs review", tone: "violet" },
  researching: { label: "researching", tone: "signal", live: true },
  assessing: { label: "assessing", tone: "signal", live: true },
  writing: { label: "writing", tone: "violet", live: true },
  verifying: { label: "verifying", tone: "signal", live: true },
  completed: { label: "completed", tone: "verified" },
  failed: { label: "failed", tone: "failed" },
  cancelled: { label: "cancelled", tone: "neutral" },
};

/** A run's status as the server stores it (the history list and the new-run page). */
export function StatusBadge({ status }: { status: ServerStatus | string }) {
  const s = LABEL[status as ServerStatus] ?? { label: status, tone: "neutral" as Tone };
  return <Badge tone={s.tone}>{s.live && <LiveDot className="mr-0.5 size-1.5" />}{s.label}</Badge>;
}
