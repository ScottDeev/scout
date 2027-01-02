"use client";
/** /runs/new: start a research run. Free runs only for now (quick or standard); own keys arrive in step 4.3. */
import { ArrowRight, Loader2, Sparkles } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { api, explain, type Usage } from "@/lib/api";
import { cn } from "@/lib/cn";
import type { Depth } from "@/lib/events";
import { DEPTH_LIMITS } from "@/lib/reducer";
import { Notice } from "./notice";

const EXAMPLES = [
  "How reliable are AI chest X-ray tools for TB screening in Nigeria?",
  "What is known about counterfeit antimalarials in Nigerian pharmacies, and how are they detected?",
  "How is NAFDAC regulating online pharmacies in Nigeria?",
];

const DEPTHS: { id: Depth; label: string; blurb: string; free: boolean }[] = [
  { id: "quick", label: "Quick", blurb: "A focused look", free: true },
  { id: "standard", label: "Standard", blurb: "Broader, with follow-ups", free: true },
  { id: "deep", label: "Deep", blurb: "Needs your own key", free: false },
];

export function NewRunForm() {
  const router = useRouter();
  const [objective, setObjective] = useState("");
  const [depth, setDepth] = useState<Depth>("quick");
  const [instructions, setInstructions] = useState("");
  const [showInstructions, setShowInstructions] = useState(false);
  const [usage, setUsage] = useState<Usage | null>(null);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => { api.usage().then(setUsage).catch(() => undefined); }, []);

  const length = objective.trim().length;
  const valid = length >= 10 && length <= 500;
  const noneLeft = usage !== null && usage.remaining === 0;
  const limits = DEPTH_LIMITS[depth];

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!valid || sending) return;
    setSending(true); setError(null);
    try {
      const { run_id } = await api.createRun({ objective: objective.trim(), depth, instructions: instructions.trim() || null });
      router.push(`/runs/${run_id}`);
    } catch (err) {
      setError(explain(err));
      setSending(false);
    }
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-6">
      <div className="panel rounded-2xl p-1.5 transition-shadow focus-within:shadow-[0_0_0_1px] focus-within:shadow-signal/40">
        <label htmlFor="objective" className="sr-only">Research question</label>
        <textarea
          id="objective" value={objective} onChange={(e) => setObjective(e.target.value)} rows={4} maxLength={500} autoFocus
          placeholder="What do you want researched? Ask a real question, the way you'd brief a research assistant."
          className="w-full resize-none rounded-xl bg-transparent px-4 py-3 text-[15px] leading-relaxed text-mist-100 placeholder:text-mist-400/70 focus:outline-none"
        />
        <div className="flex items-center justify-between px-4 pb-2 font-mono text-[11px] text-mist-400">
          <span>{length > 0 && length < 10 ? "at least 10 characters" : " "}</span>
          <span className={cn(length > 450 && "text-conflict")}>{length}/500</span>
        </div>
      </div>

      <div className="flex flex-wrap gap-2">
        {EXAMPLES.map((ex) => (
          <button key={ex} type="button" onClick={() => setObjective(ex)}
            className="group inline-flex items-center gap-1.5 rounded-full border border-white/10 bg-white/[0.02] px-3 py-1.5 text-left text-[12px] text-mist-400 transition hover:border-signal/30 hover:text-mist-100">
            <Sparkles className="size-3 text-signal/70 transition group-hover:text-signal" />{ex}
          </button>
        ))}
      </div>

      <fieldset className="flex flex-col gap-2">
        <legend className="mb-2 text-[13px] font-medium text-mist-100">Depth</legend>
        <div className="grid gap-2 sm:grid-cols-3">
          {DEPTHS.map((d) => (
            <button key={d.id} type="button" disabled={!d.free} onClick={() => setDepth(d.id)} aria-pressed={depth === d.id}
              className={cn("relative flex flex-col items-start gap-0.5 rounded-xl border px-4 py-3 text-left transition",
                depth === d.id ? "border-signal/40 bg-signal/[0.07]" : "border-white/10 hover:border-white/20",
                !d.free && "cursor-not-allowed opacity-50")}>
              {depth === d.id && <motion.span layoutId="depth" className="absolute inset-0 rounded-xl ring-1 ring-signal/50" transition={{ type: "spring", bounce: 0.2, duration: 0.4 }} />}
              <span className="text-[13px] font-medium text-mist-100">{d.label}</span>
              <span className="text-[12px] text-mist-400">{d.blurb}</span>
            </button>
          ))}
        </div>
        <AnimatePresence mode="wait">
          <motion.p key={depth} initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
            className="font-mono text-[11px] text-mist-400">
            up to {limits.questions} questions · {limits.searches} web searches · {limits.pages} pages · {limits.rounds} follow-up round{limits.rounds === 1 ? "" : "s"}
          </motion.p>
        </AnimatePresence>
      </fieldset>

      <div>
        {!showInstructions ? (
          <button type="button" onClick={() => setShowInstructions(true)} className="text-[13px] text-mist-400 hover:text-mist-100">+ Add instructions (optional)</button>
        ) : (
          <motion.div initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: "auto" }} className="flex flex-col gap-2">
            <label htmlFor="instructions" className="text-[13px] font-medium text-mist-100">Instructions</label>
            <textarea id="instructions" value={instructions} onChange={(e) => setInstructions(e.target.value)} rows={2} maxLength={1000}
              placeholder="e.g. Prefer peer-reviewed studies from the last five years."
              className="panel w-full resize-none rounded-xl px-4 py-3 text-[14px] text-mist-100 placeholder:text-mist-400/70 focus:outline-none" />
          </motion.div>
        )}
      </div>

      {error && <Notice tone="error" title="Couldn't start the run">{error}</Notice>}

      <div className="flex flex-wrap items-center gap-4">
        <button type="submit" disabled={!valid || sending || noneLeft}
          className="group inline-flex items-center gap-2 rounded-xl bg-signal px-5 py-2.5 text-[14px] font-medium text-ink-950 shadow-[0_0_30px_-6px] shadow-signal/60 transition hover:brightness-110 active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-40 disabled:shadow-none">
          {sending ? <Loader2 className="size-4 animate-spin" /> : null}
          {sending ? "Starting…" : "Start research"}
          {!sending && <ArrowRight className="size-4 transition-transform group-hover:translate-x-0.5" />}
        </button>
        {usage && (
          <span className={cn("font-mono text-[12px]", noneLeft ? "text-conflict" : "text-mist-400")}>
            {noneLeft ? "No free runs left today · resets at midnight UTC" : `${usage.remaining} of ${usage.runs_per_day} free runs left today`}
          </span>
        )}
      </div>
    </form>
  );
}
