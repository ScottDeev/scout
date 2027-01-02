"use client";
/**
 * The report. While it's written it streams in with the writer's evidence ids ([q1-e2]); once the citation
 * check has run it shows the final text, where every [n] opens the exact quote and its source (PRD §4.7).
 * Rendered with react-markdown and rehype-sanitize: the text came from a model reading the web.
 */
import { Check, Copy, Download, ExternalLink, ShieldCheck } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useMemo, useState } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import rehypeSanitize, { defaultSchema } from "rehype-sanitize";
import remarkGfm from "remark-gfm";

import { Badge } from "@/components/ui/primitives";
import { cn } from "@/lib/cn";
import type { Citation } from "@/lib/events";
import { linkCitations } from "@/lib/citations";
import { domainOf, type Evidence, type RunState } from "@/lib/reducer";

const schema = { ...defaultSchema, clobberPrefix: "" };

function CitationChip({ label, quote, domain, url, claim }: { label: string; quote?: string; domain?: string; url?: string; claim?: string | null }) {
  const [open, setOpen] = useState(false);
  return (
    <span className="relative inline-block" onMouseEnter={() => setOpen(true)} onMouseLeave={() => setOpen(false)}>
      <button
        type="button"
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        className="mx-px inline-flex translate-y-[-1px] items-center rounded-md border border-signal/25 bg-signal/10 px-1 font-mono text-[10.5px] leading-4 text-signal transition-colors hover:border-signal/60 hover:bg-signal/20"
      >
        {label}
      </button>
      <AnimatePresence>
        {open && quote && (
          <motion.span
            initial={{ opacity: 0, y: 6, scale: 0.97 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 4 }}
            transition={{ duration: 0.15 }}
            className="absolute bottom-full left-1/2 z-50 mb-2 block w-[min(22rem,80vw)] -translate-x-1/2 rounded-xl border border-white/10 bg-ink-850/95 p-3 text-left shadow-2xl shadow-black/60 backdrop-blur-xl"
          >
            <span className="mb-1.5 flex items-center gap-1.5 font-mono text-[10px] text-verified">
              <ShieldCheck className="size-3" /> quote found on the page
            </span>
            <span className="block font-mono text-[11px] leading-[1.55] text-mist-100">“{quote}”</span>
            {claim && <span className="mt-2 block text-[11.5px] leading-4 text-mist-400">{claim}</span>}
            {url && (
              <a href={url} target="_blank" rel="noopener noreferrer nofollow" className="mt-2 flex items-center gap-1 font-mono text-[10.5px] text-signal hover:underline">
                {domain} <ExternalLink className="size-2.5" />
              </a>
            )}
          </motion.span>
        )}
      </AnimatePresence>
    </span>
  );
}

export function ReportView({ state, final, className }: { state: RunState; final?: { markdown: string; citations: Citation[] }; className?: string }) {
  const showFinal = state.report.status === "ready" && final;
  const text = showFinal ? final.markdown : state.report.text;
  const evidence = useMemo(() => new Map<string, Evidence>(state.evidence.map((e) => [e.id, e])), [state.evidence]);
  const citations = useMemo(() => new Map(final?.citations.map((c) => [String(c.number), c]) ?? []), [final]);
  const components: Components = useMemo(() => ({
    a({ href, children }) {
      if (href?.startsWith("#cite-")) {
        const c = citations.get(href.slice(6));
        return <CitationChip label={String(children)} quote={c?.quote} domain={c?.domain} url={c?.source_url} claim={c?.claim} />;
      }
      if (href?.startsWith("#ev-")) {
        const e = evidence.get(href.slice(4));
        return <CitationChip label={String(children)} quote={e?.quote} domain={e ? domainOf(e.sourceUrl) : undefined} url={e?.sourceUrl} claim={e?.claim} />;
      }
      return <a href={href} target="_blank" rel="noopener noreferrer nofollow">{children}</a>;
    },
    h1: () => null, // the page already has the title
  }), [citations, evidence]);

  if (state.report.status === "none") {
    return (
      <div className={cn("grid place-items-center p-10 text-center text-[13px] text-mist-400", className)}>
        The report is written last, from verified evidence only.
      </div>
    );
  }
  return (
    <div className={cn("relative", className)}>
      <div className="prose-report text-[14.5px]">
        <ReactMarkdown remarkPlugins={[remarkGfm]} rehypePlugins={[[rehypeSanitize, schema]]} components={components}>
          {linkCitations(text)}
        </ReactMarkdown>
        {state.report.status === "streaming" && <span className="ml-0.5 inline-block h-4 w-[2px] translate-y-0.5 animate-caret bg-signal" />}
      </div>
    </div>
  );
}

export function ReportActions({ markdown, filename }: { markdown: string; filename: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="flex items-center gap-1.5">
      <button
        type="button"
        onClick={async () => { await navigator.clipboard.writeText(markdown); setCopied(true); setTimeout(() => setCopied(false), 1600); }}
        className="inline-flex items-center gap-1.5 rounded-lg border border-white/10 bg-white/[0.03] px-2.5 py-1.5 text-[12px] text-mist-300 transition hover:border-white/20 hover:text-mist-100"
      >
        {copied ? <Check className="size-3.5 text-verified" /> : <Copy className="size-3.5" />}{copied ? "Copied" : "Copy Markdown"}
      </button>
      <a
        href={`data:text/markdown;charset=utf-8,${encodeURIComponent(markdown)}`}
        download={filename}
        className="inline-flex items-center gap-1.5 rounded-lg border border-white/10 bg-white/[0.03] px-2.5 py-1.5 text-[12px] text-mist-300 transition hover:border-white/20 hover:text-mist-100"
      >
        <Download className="size-3.5" /> .md
      </a>
    </div>
  );
}

export function QualityStrip({ state }: { state: RunState }) {
  const q = state.quality as Record<string, number> | null;
  if (!q) return null;
  const items = [
    { label: "citations valid", value: `${Math.round((q.citation_valid_rate ?? 0) * 100)}%`, tone: "verified" as const },
    { label: "key findings cited", value: `${q.key_findings_cited ?? 0}/${q.key_findings ?? 0}` },
    { label: "verified quotes used", value: `${q.evidence_cited ?? 0}/${q.evidence_given ?? 0}` },
    { label: "sources cited", value: String(q.sources_cited ?? 0) },
  ];
  return (
    <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} className="flex flex-wrap gap-2">
      {items.map((i) => (
        <Badge key={i.label} tone={i.tone ?? "neutral"} className="px-2.5 py-1 text-[11px]">
          <span className="text-mist-100">{i.value}</span> {i.label}
        </Badge>
      ))}
    </motion.div>
  );
}
