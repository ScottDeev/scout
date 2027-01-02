/**
 * (state, event) → state. The one piece of logic behind the live activity view and gallery replays
 * (TECH_SPEC §9.1). Pure and immutable, so replay can rebuild any moment by folding events from the start.
 */
import type { Coverage, Depth, NodeName, RunEvent, Verdict } from "./events";

export const DEPTH_LIMITS: Record<Depth, { questions: number; searches: number; pages: number; rounds: number }> = {
  quick: { questions: 3, searches: 5, pages: 8, rounds: 1 },
  standard: { questions: 5, searches: 10, pages: 15, rounds: 2 },
  deep: { questions: 8, searches: 16, pages: 24, rounds: 2 },
};

export type RunStatus = "idle" | "queued" | "running" | "awaiting_review" | "completed" | "failed" | "cancelled";
export type NodeStatus = "waiting" | "active" | "done";

export interface Step {
  key: string;            // seq of the start event
  tool: "web_search" | "read_page" | string;
  target: string;         // the query or the URL
  status: "running" | "ok" | "failed" | "refused";
  outcome?: string;
  results?: { title: string; url: string; domain: string }[];
  round: number;
  startedAt: string;
  finishedAt?: string;
}

export interface Question {
  id: string;
  text: string;
  status: "pending" | "running" | "done" | "error";
  round: number;
  rounds: number[];
  steps: Step[];
  coverage?: Coverage;
  error?: string;
}

export interface Source {
  url: string;
  domain: string;
  title?: string;
  questionId: string;
  round: number;
  status: "ok" | "failed";
  via?: string;
  chars?: number;
  reason?: string;
  at: string;
}

export interface Evidence {
  id: string;
  questionId: string;
  round: number;
  claim: string;
  quote: string;
  sourceUrl: string;
  verdict: Verdict;
  at: string;
}

export interface Conflict { evidenceIds: string[]; summary: string; at: string }

export interface ModelCall {
  seq: number;
  model: string;
  provider: string;
  fallback: boolean;
  inputTokens: number;
  outputTokens: number;
  seconds: number;
  error?: string;
  at: string;
}

export interface Assessment { round: number; coverage: Record<string, Coverage>; followUps: { question_id: string; query: string }[]; notes: string[] }

export interface RunState {
  objective: string;
  depth: Depth;
  status: RunStatus;
  stage: NodeName | null;
  startedAt: string | null;
  lastAt: string | null;
  seconds: number | null;         // reported by the final run_status
  round: number;
  nodes: Record<NodeName, { status: NodeStatus; active: number; runs: number }>;
  questions: Question[];
  planNotes: string[];
  sources: Source[];
  evidence: Evidence[];
  conflicts: Conflict[];
  assessments: Assessment[];
  calls: ModelCall[];
  fallbacks: { model: string; provider: string; at: string }[];
  errors: { where: string; message: string; questionId?: string; at: string }[];
  report: { status: "none" | "streaming" | "ready"; text: string; citations?: number; words?: number; writtenBy?: string };
  quality: Record<string, unknown> | null;
  lastSeq: number;
}

const NODES: NodeName[] = ["plan", "review", "research", "assess", "write", "verify"];

export function initialState(objective = "", depth: Depth = "quick"): RunState {
  return {
    objective, depth, status: "idle", stage: null, startedAt: null, lastAt: null, seconds: null, round: 0,
    nodes: Object.fromEntries(NODES.map((n) => [n, { status: "waiting", active: 0, runs: 0 }])) as RunState["nodes"],
    questions: [], planNotes: [], sources: [], evidence: [], conflicts: [], assessments: [], calls: [],
    fallbacks: [], errors: [], report: { status: "none", text: "" }, quality: null, lastSeq: 0,
  };
}

const str = (v: unknown, fallback = ""): string => (typeof v === "string" ? v : fallback);
const num = (v: unknown, fallback = 0): number => (typeof v === "number" ? v : fallback);

export function domainOf(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return url;
  }
}

function updateQuestion(state: RunState, id: string, change: (q: Question) => Question): Question[] {
  return state.questions.map((q) => (q.id === id ? change(q) : q));
}

export function reduce(state: RunState, event: RunEvent): RunState {
  if (event.seq <= state.lastSeq) return state; // replayed or duplicated: already applied
  const p = event.payload;
  const at = event.ts;
  const next: RunState = { ...state, lastSeq: event.seq, lastAt: at, startedAt: state.startedAt ?? at };
  const qid = str(p.question_id);

  switch (event.type) {
    case "run_status": {
      const status = str(p.status) as RunStatus;
      const ended = ["completed", "failed", "cancelled"].includes(status);
      // A run that ended mid-step (cancelled, failed) leaves nothing running: stop the pulses and the spinners.
      const nodes = ended
        ? Object.fromEntries(Object.entries(next.nodes).map(([k, n]) => [k, n.status === "active" ? { ...n, status: "waiting" as const, active: 0 } : n])) as RunState["nodes"]
        : next.nodes;
      const questions = ended ? next.questions.map((q) => (q.status === "running" ? { ...q, status: "pending" as const } : q)) : next.questions;
      return {
        ...next,
        status,
        nodes,
        questions,
        objective: str(p.objective, state.objective),
        depth: (str(p.depth, state.depth) as Depth),
        seconds: typeof p.seconds === "number" ? p.seconds : state.seconds,
        stage: ["completed", "failed", "cancelled"].includes(status) ? null : state.stage,
      };
    }
    case "node_started": {
      const node = str(p.node) as NodeName;
      if (!(node in next.nodes)) return next;
      const n = next.nodes[node];
      const round = num(p.round, state.round);
      return {
        ...next,
        status: next.status === "idle" || next.status === "queued" ? "running" : next.status,
        stage: node,
        round: node === "research" ? Math.max(state.round, round) : state.round,
        nodes: { ...next.nodes, [node]: { status: "active", active: n.active + 1, runs: n.runs + 1 } },
        questions: qid
          ? updateQuestion(state, qid, (q) => ({ ...q, status: "running", round, rounds: q.rounds.includes(round) ? q.rounds : [...q.rounds, round] }))
          : state.questions,
      };
    }
    case "node_finished": {
      const node = str(p.node) as NodeName;
      if (!(node in next.nodes)) return next;
      const n = next.nodes[node];
      const active = Math.max(n.active - 1, 0);
      return {
        ...next,
        nodes: { ...next.nodes, [node]: { ...n, active, status: active === 0 ? "done" : "active" } },
        questions: qid ? updateQuestion(state, qid, (q) => ({ ...q, status: q.status === "error" ? "error" : "done" })) : state.questions,
      };
    }
    case "plan_ready": {
      const list = Array.isArray(p.questions) ? (p.questions as { id: string; question: string }[]) : [];
      return {
        ...next,
        questions: list.map((q) => ({ id: q.id, text: q.question, status: "pending", round: 0, rounds: [], steps: [] })),
        planNotes: Array.isArray(p.notes) ? (p.notes as string[]) : [],
      };
    }
    case "plan_review_requested":
      return { ...next, status: "awaiting_review" };
    case "round_started":
      return { ...next, round: num(p.round, state.round) };
    case "tool_call_started": {
      const step: Step = {
        key: String(event.seq), tool: str(p.tool), target: str(p.query) || str(p.url), status: "running",
        round: num(p.round), startedAt: at,
      };
      return { ...next, questions: updateQuestion(state, qid, (q) => ({ ...q, steps: [...q.steps, step] })) };
    }
    case "tool_call_finished": {
      const target = str(p.query) || str(p.url);
      const outcome = str(p.outcome);
      const status: Step["status"] = outcome.startsWith("refused") ? "refused" : outcome === "ok" || /result/.test(outcome) ? "ok" : "failed";
      return {
        ...next,
        questions: updateQuestion(state, qid, (q) => {
          const i = q.steps.findLastIndex((s) => s.status === "running" && s.tool === p.tool && s.target === target);
          if (i < 0) return q;
          const steps = [...q.steps];
          steps[i] = { ...steps[i], status, outcome, finishedAt: at, results: (p.results as Step["results"]) ?? undefined };
          return { ...q, steps };
        }),
      };
    }
    case "source_added":
    case "source_failed": {
      const url = str(p.url);
      const source: Source = {
        url, domain: domainOf(url), title: str(p.title) || undefined, questionId: qid, round: num(p.round),
        status: event.type === "source_added" ? "ok" : "failed", via: str(p.via) || undefined,
        chars: typeof p.chars === "number" ? p.chars : undefined, reason: str(p.reason) || undefined, at,
      };
      return { ...next, sources: [...state.sources, source] };
    }
    case "evidence_added": {
      const item: Evidence = {
        id: str(p.id), questionId: qid, round: num(p.round), claim: str(p.claim), quote: str(p.quote),
        sourceUrl: str(p.source_url), verdict: str(p.verdict, "verified"), at,
      };
      return { ...next, evidence: [...state.evidence, item] };
    }
    case "assessment": {
      const coverage = (p.coverage ?? {}) as Record<string, Coverage>;
      const a: Assessment = {
        round: num(p.round), coverage, followUps: (p.follow_ups as Assessment["followUps"]) ?? [],
        notes: (p.notes as string[]) ?? [],
      };
      return {
        ...next,
        assessments: [...state.assessments, a],
        questions: state.questions.map((q) => (coverage[q.id] ? { ...q, coverage: coverage[q.id] } : q)),
      };
    }
    case "conflict_found":
      return { ...next, conflicts: [...state.conflicts, { evidenceIds: (p.evidence_ids as string[]) ?? [], summary: str(p.summary), at }] };
    case "model_call": {
      const call: ModelCall = {
        seq: event.seq, model: str(p.model), provider: str(p.provider), fallback: Boolean(p.fallback),
        inputTokens: num(p.input_tokens), outputTokens: num(p.output_tokens), seconds: num(p.seconds),
        error: str(p.error) || undefined, at,
      };
      return { ...next, calls: [...state.calls, call] };
    }
    case "model_fallback":
      return { ...next, fallbacks: [...state.fallbacks, { model: str(p.model), provider: str(p.provider), at }] };
    case "report_started":
      return { ...next, report: { status: "streaming", text: "" } };
    case "report_delta":
      return { ...next, report: { ...state.report, status: "streaming", text: state.report.text + str(p.text) } };
    case "report_ready":
      return {
        ...next,
        report: { ...state.report, status: "ready", citations: num(p.citations), words: num(p.words), writtenBy: str(p.written_by) },
      };
    case "quality":
      return { ...next, quality: p };
    case "error": {
      const error = { where: str(p.where), message: str(p.message), questionId: qid || undefined, at };
      return {
        ...next,
        errors: [...state.errors, error],
        questions: qid ? updateQuestion(state, qid, (q) => ({ ...q, status: "error", error: error.message })) : state.questions,
      };
    }
    default:
      return next;
  }
}

export function fold(events: RunEvent[], upTo = events.length): RunState {
  let state = initialState();
  for (let i = 0; i < upTo; i++) state = reduce(state, events[i]);
  return state;
}

// ── Derived numbers for the gauges and the trace panel ──────────────────────────────────────────────────────
export function budget(state: RunState) {
  const limits = DEPTH_LIMITS[state.depth];
  const steps = state.questions.flatMap((q) => q.steps);
  const searches = steps.filter((s) => s.tool === "web_search" && s.status !== "refused").length;
  const pages = state.sources.length;
  const tokens = state.calls.reduce((sum, c) => sum + c.inputTokens + c.outputTokens, 0);
  return {
    searches: { used: searches, limit: limits.searches },
    pages: { used: pages, limit: limits.pages },
    questions: { used: state.questions.filter((q) => q.status === "done").length, limit: state.questions.length || limits.questions },
    rounds: { used: state.round, limit: limits.rounds },
    calls: state.calls.length,
    failedCalls: state.calls.filter((c) => c.error).length,
    tokens,
  };
}

export function elapsedSeconds(state: RunState): number {
  if (state.seconds != null && ["completed", "failed", "cancelled"].includes(state.status)) return state.seconds;
  if (!state.startedAt || !state.lastAt) return 0;
  return (Date.parse(state.lastAt) - Date.parse(state.startedAt)) / 1000;
}

export function verifiedCount(state: RunState): number {
  return state.evidence.filter((e) => e.verdict === "verified").length;
}
