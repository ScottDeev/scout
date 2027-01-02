import type { Metadata } from "next";

import { NewRunForm } from "@/components/live/new-run-form";
import { Shell } from "@/components/site/shell";

export const metadata: Metadata = { title: "New research" };

export default function NewRunPage() {
  return (
    <Shell width="max-w-3xl">
      <div className="mb-8 flex flex-col gap-2">
        <h1 className="font-display text-4xl tracking-tight text-mist-100">New research</h1>
        <p className="text-[14px] text-mist-400">Scout splits your question into smaller ones, researches them in parallel, checks every quote against its page, and writes a cited report. You watch it happen.</p>
      </div>
      <NewRunForm />
    </Shell>
  );
}
