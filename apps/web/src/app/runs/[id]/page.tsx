import type { Metadata } from "next";
import { Suspense } from "react";

import { LiveRun } from "@/components/live/live-run";
import { Shell } from "@/components/site/shell";

export const metadata: Metadata = { title: "Run" };

// params are request data: read them inside Suspense so the page shell still prerenders (Cache Components).
async function Run({ params }: { params: PageProps<"/runs/[id]">["params"] }) {
  const { id } = await params;
  return <LiveRun id={id} />;
}

export default function RunPage({ params }: PageProps<"/runs/[id]">) {
  return (
    <Shell>
      <Suspense fallback={<div className="panel h-96 animate-pulse rounded-2xl" />}><Run params={params} /></Suspense>
    </Shell>
  );
}
