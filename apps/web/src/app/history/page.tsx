import { Plus } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";

import { HistoryList } from "@/components/live/history-list";
import { Shell } from "@/components/site/shell";

export const metadata: Metadata = { title: "My runs" };

export default function HistoryPage() {
  return (
    <Shell width="max-w-4xl">
      <div className="mb-6 flex items-end justify-between gap-4">
        <div className="flex flex-col gap-1">
          <h1 className="font-display text-4xl tracking-tight text-mist-100">My runs</h1>
          <p className="text-[13px] text-mist-400">Everything you&apos;ve researched, newest first.</p>
        </div>
        <Link href="/runs/new" className="inline-flex items-center gap-1.5 rounded-lg bg-mist-100 px-3 py-1.5 text-[13px] font-medium text-ink-950 hover:bg-white"><Plus className="size-4" /> New</Link>
      </div>
      <HistoryList />
    </Shell>
  );
}
