import type { Metadata } from "next";
import { Suspense } from "react";

import { RunReport } from "@/components/live/run-report";
import { Shell } from "@/components/site/shell";

export const metadata: Metadata = { title: "Report" };

async function Report({ params }: { params: PageProps<"/runs/[id]/report">["params"] }) {
  const { id } = await params;
  return <RunReport id={id} />;
}

export default function ReportPage({ params }: PageProps<"/runs/[id]/report">) {
  return (
    <Shell width="max-w-4xl">
      <Suspense fallback={<div className="panel h-96 animate-pulse rounded-2xl" />}><Report params={params} /></Suspense>
    </Shell>
  );
}
