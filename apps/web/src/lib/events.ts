/**
 * The run events the agent emits (TECH_SPEC §9.1). The same shapes arrive over SSE for a live run and are
 * stored in gallery files for replay, so one reducer drives both.
 */
export type EventType =
  | "run_status" | "node_started" | "node_finished" | "plan_ready" | "plan_review_requested"
  | "round_started" | "tool_call_started" | "tool_call_finished" | "source_added" | "source_failed"
  | "evidence_added" | "assessment" | "conflict_found" | "model_call" | "model_fallback"
  | "report_started" | "report_delta" | "report_ready" | "quality" | "error" | "warning" | "budget";

export interface RunEvent {
  seq: number;
  type: EventType | string; // unknown types are ignored, so an older UI survives a newer agent
  ts: string;
  payload: Record<string, unknown>;
}

export type NodeName = "plan" | "review" | "research" | "assess" | "write" | "verify";
export type Depth = "quick" | "standard" | "deep";
export type Verdict = "verified" | "quote_not_found" | "page_not_read" | string;
export type Coverage = "sufficient" | "partial" | "missing";

export interface Citation {
  number: number;
  quote: string;
  domain: string;
  source_url: string;
  evidence_id?: string | null;
  question_id?: string | null;
  claim?: string | null;
}

export interface GalleryRun {
  slug: string;
  title: string;
  objective: string;
  depth: Depth;
  recorded_at: string;
  source: "live web" | "recorded pages";
  events: RunEvent[];
  report: { markdown: string; citations: Citation[] };
  summary: Record<string, unknown>;
  domains: string[];
}
