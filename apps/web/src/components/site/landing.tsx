"use client";
import {
  ArrowRight, ArrowRightLeft, Brain, Database, FlaskConical, Gauge, KeyRound, ListChecks, PenLine, Radio,
  Search, ShieldAlert, ShieldCheck, UserCheck, Workflow,
} from "lucide-react";
import { motion, useInView } from "motion/react";
import Link from "next/link";
import { useRef } from "react";

import { LandingReplay } from "@/components/activity/replay-player";
import { AnimatedNumber } from "@/components/ui/animated-number";
import { Badge, LiveDot } from "@/components/ui/primitives";
import type { GalleryRun } from "@/lib/events";
import { fold, verifiedCount } from "@/lib/reducer";
import { formatSeconds } from "@/lib/cn";
import { SITE } from "@/lib/site";

const ease = [0.2, 0.8, 0.2, 1] as const;

export function Hero({ run }: { run: GalleryRun }) {
  const words = ["A", "research", "agent"];
  return (
    <section className="relative mx-auto max-w-7xl px-5 pt-16 pb-10 sm:pt-24">
      <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.6, ease }} className="flex justify-center">
        <Link href="/gallery/tb-ai-xray" className="group inline-flex items-center gap-2 rounded-full border border-white/10 bg-white/[0.03] py-1 pr-3 pl-1.5 text-[12.5px] text-mist-300 transition hover:border-signal/30">
          <span className="flex items-center gap-1.5 rounded-full bg-signal/10 px-2 py-0.5 font-mono text-[11px] text-signal"><LiveDot className="size-1.5" />replay</span>
          A real run on the live web, start to finish
          <ArrowRight className="size-3.5 transition-transform group-hover:translate-x-0.5" />
        </Link>
      </motion.div>

      <h1 className="mx-auto mt-7 max-w-4xl text-center text-5xl leading-[1.02] font-semibold tracking-[-0.035em] text-mist-100 sm:text-7xl">
        {words.map((w, i) => (
          <motion.span key={w} className="mr-[0.22em] inline-block" initial={{ opacity: 0, y: 24, filter: "blur(8px)" }} animate={{ opacity: 1, y: 0, filter: "blur(0px)" }} transition={{ delay: 0.1 + i * 0.08, duration: 0.7, ease }}>
            {w}
          </motion.span>
        ))}
        <motion.span className="font-display font-normal italic text-gradient animate-shimmer inline-block" initial={{ opacity: 0, y: 24, filter: "blur(8px)" }} animate={{ opacity: 1, y: 0, filter: "blur(0px)" }} transition={{ delay: 0.4, duration: 0.8, ease }}>
          you can watch think.
        </motion.span>
      </h1>

      <motion.p initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.55, duration: 0.6, ease }} className="mx-auto mt-6 max-w-2xl text-center text-[17px] leading-7 text-mist-400">
        Scout splits a question into smaller ones, sends parallel agents to search the web and read the sources,
        checks every quote against the page it came from, and writes a report where each citation is verified in code.
      </motion.p>

      <motion.div initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.7, duration: 0.6, ease }} className="mt-8 flex flex-wrap justify-center gap-3">
        <Link href="/gallery/tb-ai-xray" className="group inline-flex items-center gap-2 rounded-xl bg-signal px-5 py-2.5 text-[14px] font-medium text-ink-950 shadow-[0_0_40px_-8px] shadow-signal/70 transition hover:brightness-110">
          Watch a full run <ArrowRight className="size-4 transition-transform group-hover:translate-x-0.5" />
        </Link>
        <Link href="/#how" className="inline-flex items-center gap-2 rounded-xl border border-white/10 bg-white/[0.03] px-5 py-2.5 text-[14px] text-mist-100 transition hover:border-white/20">
          How it works
        </Link>
      </motion.div>

      <motion.div
        initial={{ opacity: 0, y: 40, scale: 0.98 }}
        animate={{ opacity: 1, y: 0, scale: 1 }}
        transition={{ delay: 0.85, duration: 0.9, ease }}
        className="relative mt-16"
      >
        <div className="absolute -inset-px rounded-[22px] bg-gradient-to-b from-signal/30 via-white/5 to-transparent" />
        <div className="relative rounded-[21px] bg-ink-900/90 p-3 shadow-2xl shadow-black/60 backdrop-blur-xl sm:p-4">
          <div className="mb-3 flex items-center gap-2 px-1">
            <span className="flex gap-1.5"><i className="size-2.5 rounded-full bg-white/10" /><i className="size-2.5 rounded-full bg-white/10" /><i className="size-2.5 rounded-full bg-white/10" /></span>
            <span className="ml-2 truncate font-mono text-[11px] text-mist-400">{run.objective}</span>
            <Link href={`/gallery/${run.slug}`} className="ml-auto shrink-0 font-mono text-[11px] text-signal hover:underline">open full view →</Link>
          </div>
          <LandingReplay run={run} />
        </div>
      </motion.div>
    </section>
  );
}

function Counter({ to, suffix = "", decimals = 0 }: { to: number; suffix?: string; decimals?: number }) {
  const ref = useRef<HTMLSpanElement>(null);
  const seen = useInView(ref, { once: true, margin: "-80px" });
  return <span ref={ref}><AnimatedNumber value={seen ? to : 0} format={(n) => n.toFixed(decimals) + suffix} /></span>;
}

export function Proof() {
  const stats = [
    { value: <Counter to={SITE.citedRecall.scout} decimals={1} suffix="%" />, label: "of must-find evidence cited", sub: `vs ${SITE.citedRecall.baseline}% for a single model call, on ${SITE.citedRecall.topics} real topics` },
    { value: <Counter to={SITE.citationsValid} suffix="%" />, label: "citations verified in code", sub: "each points to a quote found on its page" },
    { value: <Counter to={SITE.judgeAgreement} suffix="%" />, label: "judge agreement with a human", sub: "the LLM judge is calibrated, and its error bar is shown" },
    { value: <span>$0</span>, label: "to run", sub: "free tiers only, with quotas and fallbacks" },
  ];
  return (
    <section className="mx-auto max-w-7xl px-5 py-10">
      <div className="grid gap-px overflow-hidden rounded-2xl border border-white/[0.06] bg-white/[0.06] sm:grid-cols-2 lg:grid-cols-4">
        {stats.map((s, i) => (
          <motion.div key={s.label} initial={{ opacity: 0 }} whileInView={{ opacity: 1 }} viewport={{ once: true }} transition={{ delay: i * 0.08 }} className="bg-ink-950/90 p-6">
            <div className="font-mono text-4xl font-medium tracking-tight text-mist-100 tabular-nums">{s.value}</div>
            <div className="mt-2 text-[14px] text-mist-100">{s.label}</div>
            <div className="mt-1 text-[12.5px] leading-5 text-mist-400">{s.sub}</div>
          </motion.div>
        ))}
      </div>
    </section>
  );
}

const STEPS = [
  { icon: Brain, title: "Plan", text: "The objective becomes 3–8 focused questions, each with first searches. You can review and edit the plan first.", tone: "text-violet" },
  { icon: Search, title: "Research in parallel", text: "One agent per question searches the web and reads pages, inside hard limits on searches, pages and model calls.", tone: "text-signal" },
  { icon: ListChecks, title: "Check coverage", text: "A reviewer judges each question sufficient, partial or missing, flags disagreeing sources, and orders a bounded follow-up round.", tone: "text-signal" },
  { icon: PenLine, title: "Write", text: "The report is written from verified evidence only. Quotes that weren't found on their page never reach the writer.", tone: "text-violet" },
  { icon: ShieldCheck, title: "Verify", text: "Code checks that every citation points to real, verified evidence, and flags any key finding without one.", tone: "text-verified" },
];

export function HowItWorks() {
  return (
    <section id="how" className="mx-auto max-w-7xl scroll-mt-20 px-5 py-20">
      <SectionTitle eyebrow="How a run works" title="Five steps, one graph, every step saved" text="Scout is a single LangGraph workflow. After every step, its state is checkpointed to Postgres, so a run survives a server restart and carries on where it stopped." />
      <div className="relative mt-12 grid gap-4 md:grid-cols-5">
        <motion.div aria-hidden className="absolute top-7 right-[10%] left-[10%] hidden h-px origin-left bg-gradient-to-r from-violet/50 via-signal/60 to-verified/50 md:block" initial={{ scaleX: 0 }} whileInView={{ scaleX: 1 }} viewport={{ once: true, margin: "-100px" }} transition={{ duration: 1.4, ease }} />
        {STEPS.map((s, i) => (
          <motion.div key={s.title} initial={{ opacity: 0, y: 20 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true, margin: "-80px" }} transition={{ delay: 0.15 + i * 0.12, duration: 0.6, ease }} className="relative flex flex-col items-start gap-3">
            <span className={`relative grid size-14 place-items-center rounded-2xl border border-white/10 bg-ink-900 ${s.tone}`}>
              <s.icon className="size-5" />
              <span className="absolute -top-2 -right-2 grid size-5 place-items-center rounded-full border border-white/10 bg-ink-850 font-mono text-[10px] text-mist-400">{i + 1}</span>
            </span>
            <h3 className="text-[15px] font-medium text-mist-100">{s.title}</h3>
            <p className="text-[13px] leading-6 text-mist-400">{s.text}</p>
          </motion.div>
        ))}
      </div>
    </section>
  );
}

const FEATURES = [
  { icon: Workflow, title: "Agent orchestration", text: "LangGraph fan-out to parallel agents, a bounded coverage loop, and Postgres checkpoints after every step." },
  { icon: Gauge, title: "Hard budgets", text: "Searches, pages, model calls and rounds are limited per depth in code, not in the prompt." },
  { icon: ShieldCheck, title: "Quotes verified in code", text: "Every quote is matched against the page it came from. Unverified evidence never reaches the writer." },
  { icon: UserCheck, title: "Human in the loop", text: "Pause after planning to approve or edit the questions, with a LangGraph interrupt that survives restarts." },
  { icon: ArrowRightLeft, title: "Fallbacks and a circuit breaker", text: "Rate limits switch provider at once; an overloaded model is skipped for a while instead of retried forever." },
  { icon: FlaskConical, title: "Evaluated against baselines", text: "Scout vs a single call, at the same budget, on 15 topics, with an LLM judge calibrated against hand labels." },
  { icon: Radio, title: "Streaming and tracing", text: "Every step streams over SSE with gap-free reconnects. Every model call is traced in Langfuse." },
  { icon: Database, title: "Durable background jobs", text: "A Postgres queue with leases and heartbeats: a crashed run is picked up and resumed, not lost." },
  { icon: KeyRound, title: "Your key, never stored", text: "Bring your own key: held in memory only, and a test searches every table, event and log for it." },
  { icon: ShieldAlert, title: "Defences for agents", text: "Prompt-injection canaries, an SSRF guard on every fetch, and read-only tools, each with a test." },
];

export function Engineering() {
  return (
    <section id="engineering" className="mx-auto max-w-7xl scroll-mt-20 px-5 py-20">
      <SectionTitle eyebrow="Engineering" title="Built like a production system" text="Each piece below is visible in the product or proven by a test. Free tiers only: the constraints shaped the design." />
      <div className="mt-12 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
        {FEATURES.map((f, i) => (
          <motion.div
            key={f.title}
            initial={{ opacity: 0, y: 16 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true, margin: "-60px" }}
            transition={{ delay: (i % 5) * 0.06, duration: 0.5, ease }}
            whileHover={{ y: -3 }}
            className="group relative overflow-hidden rounded-2xl border border-white/[0.07] bg-ink-900/60 p-5 transition-colors hover:border-signal/25"
          >
            <div className="absolute inset-0 bg-[radial-gradient(400px_circle_at_var(--x,50%)_0%,rgba(94,234,212,0.08),transparent_60%)] opacity-0 transition-opacity duration-500 group-hover:opacity-100" />
            <f.icon className="relative size-5 text-signal" />
            <h3 className="relative mt-4 text-[14px] font-medium text-mist-100">{f.title}</h3>
            <p className="relative mt-1.5 text-[12.5px] leading-5 text-mist-400">{f.text}</p>
          </motion.div>
        ))}
      </div>
    </section>
  );
}

export function GalleryCards({ runs }: { runs: GalleryRun[] }) {
  return (
    <section id="gallery" className="mx-auto max-w-7xl scroll-mt-20 px-5 py-20">
      <SectionTitle eyebrow="Gallery" title="Replay real runs" text="Each replay is the exact stream of events the agent emitted, at the original rhythm (sped up). Nothing is staged." />
      <div className="mt-12 grid gap-4 md:grid-cols-2">
        {runs.map((run, i) => {
          const s = fold(run.events);
          const stats = [
            [s.questions.length, "questions"], [s.sources.filter((x) => x.status === "ok").length, "pages read"],
            [verifiedCount(s), "verified quotes"], [s.report.citations ?? 0, "citations"],
          ] as const;
          return (
            <motion.div key={run.slug} initial={{ opacity: 0, y: 20 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true }} transition={{ delay: i * 0.1, duration: 0.6, ease }}>
              <Link href={`/gallery/${run.slug}`} className="group relative flex h-full flex-col overflow-hidden rounded-2xl border border-white/[0.07] bg-ink-900/60 p-6 transition hover:border-signal/30">
                <div className="absolute inset-x-0 top-0 h-px bg-gradient-to-r from-transparent via-signal/50 to-transparent opacity-0 transition-opacity group-hover:opacity-100" />
                <div className="flex flex-wrap gap-1.5">
                  <Badge tone={run.source === "live web" ? "signal" : "neutral"}>{run.source}</Badge>
                  <Badge>{run.depth}</Badge>
                  <Badge>{formatSeconds(s.seconds ?? 0)}</Badge>
                </div>
                <h3 className="mt-4 font-display text-2xl leading-tight text-mist-100">{run.objective}</h3>
                <div className="mt-6 grid grid-cols-4 gap-3">
                  {stats.map(([n, label]) => (
                    <div key={label}>
                      <div className="font-mono text-xl text-mist-100">{n}</div>
                      <div className="text-[11.5px] text-mist-400">{label}</div>
                    </div>
                  ))}
                </div>
                <div className="mt-6 flex flex-wrap gap-1.5">
                  {run.domains.slice(0, 5).map((d) => <span key={d} className="font-mono text-[10.5px] text-mist-400">{d}</span>)}
                </div>
                <span className="mt-6 inline-flex items-center gap-1.5 text-[13px] text-signal">Replay this run <ArrowRight className="size-3.5 transition-transform group-hover:translate-x-1" /></span>
              </Link>
            </motion.div>
          );
        })}
      </div>
    </section>
  );
}

function SectionTitle({ eyebrow, title, text }: { eyebrow: string; title: string; text: string }) {
  return (
    <motion.div initial={{ opacity: 0, y: 14 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true, margin: "-80px" }} transition={{ duration: 0.6, ease }} className="max-w-2xl">
      <span className="font-mono text-[11.5px] tracking-wider text-signal uppercase">{eyebrow}</span>
      <h2 className="mt-3 text-3xl font-semibold tracking-tight text-mist-100 sm:text-4xl">{title}</h2>
      <p className="mt-3 text-[15px] leading-7 text-mist-400">{text}</p>
    </motion.div>
  );
}
