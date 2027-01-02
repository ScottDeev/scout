"use client";
/** /runs/[id]: a run you started, live. The same ActivityView as the gallery, fed by the SSE stream. */
import { FileText, Loader2, RefreshCw, Square } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { ActivityView } from "@/components/activity/activity-view";
import { LiveDot } from "@/components/ui/primitives";
import { explain, TERMINAL } from "@/lib/api";
import { cn } from "@/lib/cn";
import { useLiveRun, type Connection } from "@/lib/use-live-run";
import { Notice } from "./notice";

const CONNECTION: Record<Connection, { label: string; tone: "signal" | "conflict" | "failed" | "verified" | null }> = {
  connecting: { label: "connecting…", tone: "conflict" },
  live: { label: "live", tone: "signal" },
  reconnecting: { label: "reconnecting…", tone: "conflict" },
  closed: { label: "stream closed", tone: null },
  error: { label: "unavailable", tone: "failed" },
};

export function LiveRun({ id }: { id: string }) {
  const run = useLiveRun(id);
  const { detail, state, connection, error } = run;
  const [cancelling, setCancelling] = useState<"idle" | "confirm" | "sending">("idle");
  const [cancelError, setCancelError] = useState<string | null>(null);

  if (error?.status === 404) {
    return <Notice tone="error" title="Run not found">It doesn&apos;t exist, or it was started from another browser or account.</Notice>;
  }
  if (!detail) return <LiveSkeleton unreachable={Boolean(error?.unreachable)} onRetry={run.retry} />;

  const finished = TERMINAL.includes(detail.status) || ["completed", "failed", "cancelled"].includes(state.status);
  const c = CONNECTION[connection];

  async function cancel() {
    if (cancelling === "idle") { setCancelling("confirm"); return; }
    setCancelling("sending");
    try { await run.cancel(); } catch (e) { setCancelError(explain(e)); setCancelling("idle"); }
  }

  const controls = (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-3">
        <span className="inline-flex items-center gap-2 rounded-full border border-white/10 bg-white/[0.03] px-3 py-1 font-mono text-[11px] text-mist-300">
          {c.tone ? <LiveDot tone={c.tone} className="size-1.5" /> : <span className="size-1.5 rounded-full bg-mist-400/50" />}
          {c.label}
        </span>
        <span className="font-mono text-[11px] text-mist-400">event {state.lastSeq}</span>
        <div className="ml-auto flex items-center gap-2">
          {!finished && detail.status !== "awaiting_review" && (
            <button type="button" onClick={cancel} disabled={cancelling === "sending"}
              onBlur={() => cancelling === "confirm" && setCancelling("idle")}
              className={cn("inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-[12px] transition",
                cancelling === "confirm" ? "border-failed/40 bg-failed/10 text-failed" : "border-white/10 text-mist-300 hover:border-white/20 hover:text-mist-100")}>
              {cancelling === "sending" ? <Loader2 className="size-3.5 animate-spin" /> : <Square className="size-3" />}
              {cancelling === "confirm" ? "Click again to stop the run" : "Cancel run"}
            </button>
          )}
          {detail.status === "completed" && (
            <Link href={`/runs/${id}/report`} className="inline-flex items-center gap-1.5 rounded-lg bg-mist-100 px-3 py-1.5 text-[12px] font-medium text-ink-950 transition hover:bg-white">
              <FileText className="size-3.5" /> Open report
            </Link>
          )}
        </div>
      </div>
      {cancelError && <Notice tone="error" title="Couldn't cancel">{cancelError}</Notice>}
      {error && connection === "reconnecting" && (
        <Notice tone="warn" title="Connection lost, retrying">{explain(error)}</Notice>
      )}
      {detail.status === "failed" && (
        <Notice tone="error" title="The run failed">{detail.error?.message ?? detail.error?.reason ?? "See the trace for what went wrong."}</Notice>
      )}
      {detail.status === "cancelled" && <Notice tone="info" title="Run cancelled">It stopped at the next safe point. Nothing half-finished was saved.</Notice>}
      {detail.status === "awaiting_review" && (
        <Notice tone="info" title="Waiting for your plan review">The plan is ready. Reviewing and editing it arrives in the next update.</Notice>
      )}
      {detail.status === "queued" && state.lastSeq === 0 && (
        <Notice tone="info" title="Queued">The agent server runs one research at a time. Yours starts as soon as it&apos;s free.</Notice>
      )}
    </div>
  );

  return <ActivityView state={state} source="live web" final={run.report ?? undefined} controls={controls} />;
}

function LiveSkeleton({ unreachable, onRetry }: { unreachable: boolean; onRetry: () => void }) {
  if (unreachable) {
    return (
      <Notice tone="warn" title="Can't reach the agent server"
        action={<button type="button" onClick={onRetry} className="inline-flex items-center gap-1 text-[12px] text-signal hover:underline"><RefreshCw className="size-3" /> Try again</button>}>
        It may be waking up: free hosting sleeps after 15 minutes idle and takes about a minute to start. Retrying automatically.
      </Notice>
    );
  }
  return (
    <div className="flex flex-col gap-4" aria-busy="true">
      {[56, 190, 320].map((h, i) => (
        <div key={i} className="panel animate-pulse rounded-2xl" style={{ height: h }} />
      ))}
    </div>
  );
}
