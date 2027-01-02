"use client";
/** /history: my runs, newest first, paged with the API's `next_before` cursor. */
import { ArrowRight, Loader2, Plus } from "lucide-react";
import { motion } from "motion/react";
import Link from "next/link";
import { useEffect, useState } from "react";

import { api, explain, type RunSummary } from "@/lib/api";
import { Badge } from "@/components/ui/primitives";
import { Notice } from "./notice";
import { StatusBadge } from "./status";

const when = (iso: string) => new Date(iso).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

export function HistoryList() {
  const [runs, setRuns] = useState<RunSummary[] | null>(null);
  const [next, setNext] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.listRuns().then((r) => { setRuns(r.runs); setNext(r.next_before); }).catch((e) => setError(explain(e)));
  }, []);

  async function more() {
    if (!next) return;
    setLoading(true);
    try { const r = await api.listRuns(next); setRuns((old) => [...(old ?? []), ...r.runs]); setNext(r.next_before); }
    catch (e) { setError(explain(e)); }
    finally { setLoading(false); }
  }

  if (error && !runs) return <Notice tone="warn" title="Couldn't load your runs">{error}</Notice>;
  if (!runs) return <div className="flex flex-col gap-2">{[0, 1, 2].map((i) => <div key={i} className="panel h-[72px] animate-pulse rounded-xl" />)}</div>;
  if (runs.length === 0) {
    return (
      <div className="panel flex flex-col items-center gap-3 rounded-2xl px-6 py-14 text-center">
        <span className="text-[15px] font-medium text-mist-100">No runs yet</span>
        <span className="max-w-sm text-[13px] text-mist-400">Start one and watch the agent plan, search, check its quotes and write the report.</span>
        <Link href="/runs/new" className="mt-2 inline-flex items-center gap-1.5 rounded-lg bg-signal px-4 py-2 text-[13px] font-medium text-ink-950"><Plus className="size-4" /> New research</Link>
      </div>
    );
  }
  return (
    <div className="flex flex-col gap-2">
      {runs.map((run, i) => (
        <motion.div key={run.id} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: Math.min(i, 10) * 0.03 }}>
          <Link href={run.status === "completed" ? `/runs/${run.id}/report` : `/runs/${run.id}`}
            className="panel group flex items-center gap-4 rounded-xl px-4 py-3.5 transition hover:border-white/15 hover:bg-white/[0.02]">
            <div className="flex min-w-0 flex-1 flex-col gap-1.5">
              <span className="truncate text-[14px] text-mist-100">{run.objective}</span>
              <div className="flex flex-wrap items-center gap-2">
                <StatusBadge status={run.status} />
                <Badge>{run.depth}</Badge>
                {run.mode === "byok" && <Badge tone="violet">own key</Badge>}
                <span className="font-mono text-[11px] text-mist-400">{when(run.created_at)}</span>
              </div>
            </div>
            <ArrowRight className="size-4 shrink-0 text-mist-400 transition group-hover:translate-x-0.5 group-hover:text-mist-100" />
          </Link>
        </motion.div>
      ))}
      {next && (
        <button type="button" onClick={more} disabled={loading} className="mt-2 self-center rounded-lg border border-white/10 px-4 py-2 text-[13px] text-mist-300 hover:text-mist-100">
          {loading ? <Loader2 className="size-4 animate-spin" /> : "Load more"}
        </button>
      )}
    </div>
  );
}
