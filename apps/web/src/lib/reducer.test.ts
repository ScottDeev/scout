import { describe, expect, it } from "vitest";

import tb from "@/gallery/tb-ai-xray.json";
import standard from "@/gallery/tb-screening-standard.json";
import type { GalleryRun, RunEvent } from "./events";
import { budget, elapsedSeconds, fold, initialState, reduce, verifiedCount } from "./reducer";

const live = tb as unknown as GalleryRun;
const replayed = standard as unknown as GalleryRun;
const ev = (seq: number, type: string, payload: Record<string, unknown> = {}): RunEvent => ({
  seq, type, ts: `2027-01-02T10:00:${String(seq).padStart(2, "0")}Z`, payload,
});

describe("a recorded live-web run, folded from start to finish", () => {
  const state = fold(live.events);

  it("ends completed with the plan's questions all done", () => {
    expect(state.status).toBe("completed");
    expect(state.objective).toBe(live.objective);
    expect(state.questions.map((q) => q.id)).toEqual(["q1", "q2", "q3"]);
    expect(state.questions.every((q) => q.status === "done")).toBe(true);
    expect(state.stage).toBeNull();
  });

  it("counts what the summary counted", () => {
    const b = budget(state);
    const summary = live.summary as { searches: number; pages: number; model_calls: Record<string, number>;
      evidence_verified: string; seconds: number };
    expect(b.searches.used).toBe(summary.searches);
    expect(b.pages.used).toBe(summary.pages);
    expect(b.calls).toBe(Object.values(summary.model_calls).reduce((a, n) => a + n, 0));
    expect(`${verifiedCount(state)}/${state.evidence.length}`).toBe(summary.evidence_verified);
    expect(elapsedSeconds(state)).toBe(summary.seconds);
  });

  it("pairs every tool call with its result", () => {
    const steps = state.questions.flatMap((q) => q.steps);
    expect(steps.length).toBeGreaterThan(0);
    expect(steps.every((s) => s.status !== "running")).toBe(true);
  });

  it("streams the report and marks it ready", () => {
    expect(state.report.status).toBe("ready");
    expect(state.report.text).toContain("## Executive summary");
    expect(state.conflicts.length).toBe(1);
  });
});

describe("a standard-depth replay with a follow-up round", () => {
  const state = fold(replayed.events);
  it("records every round and the coverage judgement", () => {
    expect(state.round).toBe(2);
    expect(state.assessments.length).toBe(3);
    expect(state.questions.some((q) => q.rounds.length === 3)).toBe(true);
    expect(state.nodes.assess.runs).toBe(3);
  });
});

describe("the reducer's rules", () => {
  it("ignores an event it has already applied (reconnects replay the backlog)", () => {
    const once = reduce(initialState(), ev(1, "source_added", { url: "https://a.example/x", question_id: "q1" }));
    expect(reduce(once, ev(1, "source_added", { url: "https://a.example/x", question_id: "q1" }))).toBe(once);
  });

  it("ignores event types it doesn't know", () => {
    const s = reduce(initialState(), ev(1, "something_new", { x: 1 }));
    expect(s.lastSeq).toBe(1);
    expect(s.sources).toEqual([]);
  });

  it("keeps the research node active until every parallel branch finishes", () => {
    let s = initialState();
    s = reduce(s, ev(1, "plan_ready", { questions: [{ id: "q1", question: "a" }, { id: "q2", question: "b" }] }));
    s = reduce(s, ev(2, "node_started", { node: "research", question_id: "q1", round: 0 }));
    s = reduce(s, ev(3, "node_started", { node: "research", question_id: "q2", round: 0 }));
    s = reduce(s, ev(4, "node_finished", { node: "research", question_id: "q1", round: 0 }));
    expect(s.nodes.research.status).toBe("active");
    s = reduce(s, ev(5, "node_finished", { node: "research", question_id: "q2", round: 0 }));
    expect(s.nodes.research.status).toBe("done");
    expect(s.questions.map((q) => q.status)).toEqual(["done", "done"]);
  });

  it("marks a lane as failed when its research errors, and keeps it failed", () => {
    let s = reduce(initialState(), ev(1, "plan_ready", { questions: [{ id: "q1", question: "a" }] }));
    s = reduce(s, ev(2, "error", { where: "research", question_id: "q1", message: "RuntimeError: 503" }));
    s = reduce(s, ev(3, "node_finished", { node: "research", question_id: "q1" }));
    expect(s.questions[0].status).toBe("error");
  });

  it("counts a refused search as not spending budget", () => {
    let s = reduce(initialState("o", "quick"), ev(1, "plan_ready", { questions: [{ id: "q1", question: "a" }] }));
    s = reduce(s, ev(2, "tool_call_started", { question_id: "q1", tool: "web_search", query: "x" }));
    s = reduce(s, ev(3, "tool_call_finished", { question_id: "q1", tool: "web_search", query: "x", outcome: "refused: budget" }));
    expect(budget(s).searches.used).toBe(0);
  });

  it("pauses for plan review", () => {
    expect(reduce(initialState(), ev(1, "plan_review_requested")).status).toBe("awaiting_review");
  });
});

describe("replay timing", async () => {
  const { gapMs, replayDurationMs } = await import("./replay");
  it("compresses long waits so a 7-minute run replays in about a minute", () => {
    const ms = replayDurationMs(live.events, 1);
    expect(ms).toBeGreaterThan(20_000);
    expect(ms).toBeLessThan(120_000);
    expect(replayDurationMs(live.events, 4)).toBeCloseTo(ms / 4);
    expect(Math.max(...live.events.map((_, i) => gapMs(live.events, i)))).toBeLessThanOrEqual(1400);
  });

  it("stops every active step when a run is cancelled mid-step", () => {
    let s = initialState("x", "quick");
    s = reduce(s, ev(1, "run_status", { status: "running" }));
    s = reduce(s, ev(2, "node_started", { node: "plan" }));
    s = reduce(s, ev(3, "run_status", { status: "cancelled" }));
    expect(s.status).toBe("cancelled");
    expect(Object.values(s.nodes).some((n) => n.status === "active")).toBe(false);
  });
});
