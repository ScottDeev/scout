"use client";
/** /runs/[id]/report: the finished report on its own page, with the quality strip, citations and export. */
import { ArrowLeft } from "lucide-react";
import Link from "next/link";

import { QualityStrip, ReportActions, ReportView } from "@/components/activity/report-view";
import { Badge } from "@/components/ui/primitives";
import { useLiveRun } from "@/lib/use-live-run";
import { Notice } from "./notice";

export function RunReport({ id }: { id: string }) {
  const { state, detail, report, error } = useLiveRun(id);   // the same events rebuild the quality numbers
  if (error?.status === 404) return <Notice tone="error" title="Run not found" />;
  if (!detail) return <div className="panel h-96 animate-pulse rounded-2xl" />;
  if (!detail.has_report) {
    return (
      <Notice tone="info" title="No report yet"
        action={<Link href={`/runs/${id}`} className="text-[12px] text-signal hover:underline">Watch the run</Link>}>
        This run is {detail.status.replace("_", " ")}.
      </Notice>
    );
  }
  const slug = detail.objective.toLowerCase().replace(/[^a-z0-9]+/g, "-").slice(0, 50).replace(/-$/, "");
  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center gap-3">
        <Link href={`/runs/${id}`} className="inline-flex items-center gap-1 font-mono text-[12px] text-mist-400 hover:text-mist-100"><ArrowLeft className="size-3" /> activity</Link>
        <Badge tone="verified">report</Badge>
        <Badge>{detail.depth}</Badge>
        <div className="ml-auto">{report && <ReportActions markdown={report.markdown} filename={`scout-${slug || "report"}.md`} />}</div>
      </div>
      <h1 className="font-display text-3xl leading-tight tracking-tight text-mist-100 sm:text-4xl">{detail.objective}</h1>
      <QualityStrip state={state} />
      <div className="panel rounded-2xl px-5 py-6 sm:px-10 sm:py-8">
        <ReportView state={{ ...state, report: { ...state.report, status: report ? "ready" : state.report.status } }} final={report ?? undefined} />
      </div>
    </div>
  );
}
