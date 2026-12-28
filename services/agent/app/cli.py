"""Run Scout from the terminal, end to end (TECH_SPEC §17, Phase 1).

    uv run -m app.cli --topic ng-sickle-cell-poc-tests             # replay a recorded topic: no Tavily credits
    uv run -m app.cli "How reliable are ... in Nigeria?" --depth quick   # live web: spends Tavily credits
    add --dry-run to print the most a run can spend, without running it

It prints each step as it happens, streams the report as it's written, and saves the run to
runs/<time>-<slug>/: report.md, events.jsonl and summary.json (git-ignored).

Free mode: Gemini Flash plans and writes, Flash-Lite researches and checks coverage. When Gemini can't
serve a call (rate limited, or still overloaded after retries), Groq's gpt-oss-120b takes the planner,
coverage check and writer, and Gemini 3.1 Flash-Lite the research agents.
"""
import argparse
import asyncio
import json
import re
import resource
import sys
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from app.agent.budget import reserve
from app.core.config import DEPTH_LIMITS, Depth, Settings, get_settings
from app.events import EventLog, RunEvent
from app.graph.context import ResearchContext
from app.graph.run import run_research
from app.llm.models import MissingKey, chat_model, fallback_model
from app.observability.tracing import flush, tracing_config
from app.tools.fallback import FallbackReader, TavilyExtractReader
from app.tools.literature import NcbiReader, RoutingReader
from app.tools.reader import HttpReader
from app.tools.search import TavilySearch

RUNS_DIR = Path(__file__).parent.parent / "runs"


def ceiling(depth: Depth, live: bool) -> dict[str, int]:
    """The most one run can spend. Most runs use far less (the plan check and the eval show typical use)."""
    limits = DEPTH_LIMITS[depth]
    agents = limits.questions + reserve(limits.searches, limits.extra_rounds)
    return {"flash_calls": 4,                                             # plan and report, one retry each
            "flash_lite_calls": agents * (limits.worker_model_calls + 1) + limits.extra_rounds + 1,
            "tavily_credits": limits.searches + limits.pages if live else 0}   # searches + page fallbacks


class Printer:
    """Turns events into short terminal lines; streams the report text as it arrives."""

    def __init__(self, verbose: bool = False, out=sys.stdout):
        self.verbose, self.out, self.started = verbose, out, time.monotonic()

    def line(self, text: str) -> None:
        self.out.write(f"[{time.monotonic() - self.started:6.1f}s] {text}\n")
        self.out.flush()

    def __call__(self, event: RunEvent) -> None:  # noqa: C901 - one branch per event type, kept flat on purpose
        p, kind = event.payload, event.type
        if kind == "run_status":
            self.line(f"run {p['status']}" + (f" in {p['seconds']}s" if "seconds" in p else ""))
        elif kind == "plan_ready":
            self.line(f"plan: {len(p['questions'])} questions")
            for q in p["questions"]:
                self.line(f"  {q['id']}: {q['question']}")
        elif kind == "round_started":
            self.line(f"follow-up round {p['round']}: {', '.join(p['questions'])}")
        elif kind == "tool_call_finished" and p["tool"] == "web_search":
            self.line(f"  {p['question_id']} search \"{p['query']}\" → {p['outcome']}")
        elif kind == "tool_call_finished" and p["tool"] == "read_page":
            self.line(f"  {p['question_id']} read {p['url'][:90]} → {p['outcome']}")
        elif kind == "evidence_added":
            mark = "✓" if p["verdict"] == "verified" else "✗"
            self.line(f"  {p['question_id']} evidence {p['id']} {mark} {p['verdict']}")
        elif kind == "assessment":
            coverage = ", ".join(f"{q} {c}" for q, c in p["coverage"].items())
            self.line(f"coverage check, round {p['round']}: {coverage} → {len(p['follow_ups'])} follow-ups")
        elif kind == "conflict_found":
            self.line(f"conflict {' vs '.join(p['evidence_ids'])}: {p['summary']}")
        elif kind == "model_fallback":
            self.line(f"  ↪ Gemini unavailable: this call goes to the fallback, {p['model']}")
        elif kind == "report_started":
            self.line("writing the report" + (f" (attempt {p['attempt']})" if p["attempt"] > 1 else "") + "\n")
        elif kind == "report_delta":
            self.out.write(p["text"])
            self.out.flush()
        elif kind == "report_ready":
            self.out.write("\n\n")
            self.line(f"report checked: {p['citations']} references, {p['words']} words")
        elif kind == "error":
            self.line(f"! {p['message']}")
        elif kind == "model_call" and self.verbose:
            self.line(f"  model {p['model']}: {p['input_tokens']}→{p['output_tokens']} tokens, {p['seconds']}s"
                      + (f", {p['error']}" if p.get("error") else ""))


def peak_memory_mb() -> float:
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(peak / (1024 * 1024 if sys.platform == "darwin" else 1024), 1)   # bytes on macOS, KB on Linux


def summarize(state: dict, ctx: ResearchContext, seconds: float, tavily: TavilyExtractReader | None,
              live: bool) -> dict:
    calls = [e.payload for e in ctx.events.of("model_call")]
    by_model = Counter(c["model"] for c in calls)
    evidence = [ctx.store.evidence[i] for i in state.get("evidence_ids", [])]
    quality = ctx.store.report.quality if ctx.store.report else None
    searches = ctx.budget.searches_used if ctx.budget else 0
    return {
        "status": "completed" if ctx.store.report else "failed",
        "questions_done": f"{sum(q.status == 'done' for q in state.get('questions', []))}"
                          f"/{len(state.get('questions', []))}",
        "evidence_verified": f"{sum(e.verified for e in evidence)}/{len(evidence)}",
        "citation_valid_rate": quality.citation_valid_rate if quality else None,
        "report_issues": len(quality.issues) if quality else None,
        "rounds": max((r.round for r in state.get("worker_runs", [])), default=0) + 1,
        "searches": searches,
        "pages": ctx.budget.pages_used if ctx.budget else 0,
        "model_calls": dict(by_model),
        "fallback_calls": sum(c["fallback"] for c in calls),
        "failed_model_calls": sum(bool(c.get("error")) for c in calls),
        "input_tokens": sum(c["input_tokens"] for c in calls),
        "output_tokens": sum(c["output_tokens"] for c in calls),
        "tavily_credits": (searches + (tavily.calls if tavily else 0)) if live else 0,
        "errors": state.get("errors", []),
        "seconds": round(seconds, 1),
        "peak_memory_mb": peak_memory_mb(),
    }


def run_dir(objective: str, root: Path = RUNS_DIR) -> Path:
    slug = re.sub(r"[^a-z0-9]+", "-", objective.lower()).strip("-")[:40] or "run"
    return root / f"{datetime.now(UTC):%Y%m%d-%H%M%S}-{slug}"


async def execute(objective: str, depth: Depth, ctx: ResearchContext, out_dir: Path, *, live: bool,
                  instructions: str | None = None, tavily: TavilyExtractReader | None = None) -> dict:
    """Run once, then save the report, every event and a summary."""
    started = time.monotonic()
    try:
        state = await run_research(objective, depth, ctx, run_id=out_dir.name, instructions=instructions)
    except Exception:  # noqa: BLE001 - the events and the failure are still saved below
        state = {}
    summary = summarize(state, ctx, time.monotonic() - started, tavily, live)
    out_dir.mkdir(parents=True, exist_ok=True)
    if ctx.store.report:
        (out_dir / "report.md").write_text(ctx.store.report.markdown, encoding="utf-8")
    (out_dir / "events.jsonl").write_text("".join(e.model_dump_json() + "\n" for e in ctx.events.events),
                                          encoding="utf-8")
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


ROLES = ("planner", "worker", "assessor", "writer")


def models(settings: Settings) -> tuple[dict, dict]:
    primary = {role: chat_model(role, settings) for role in ROLES}
    fallbacks = {role: model for role in ROLES if (model := fallback_model(role, settings)) is not None}
    if missing := [role for role in ROLES if role not in fallbacks]:
        print(f"No fallback for {', '.join(missing)} (key missing): those calls fail if Gemini can't serve them.")
    return primary, fallbacks


def build_context(args, settings: Settings,
                  events: EventLog) -> tuple[ResearchContext, list, TavilyExtractReader | None]:
    """The live web (Tavily, our readers) or a recorded topic (no credits). Returns closers for clients."""
    m, fallbacks = models(settings)
    trace = tracing_config("scout-cli", session_id=f"cli-{datetime.now(UTC):%Y%m%d-%H%M%S}", tags=["cli"])
    common = dict(worker=m["worker"], planner=m["planner"], assessor=m["assessor"], writer=m["writer"],
                  fallbacks=fallbacks, events=events, trace=trace)
    if args.topic:
        from app.tools.fixtures import FixtureReader, FixtureSearch, TopicCorpus  # replay only
        from evaluation.topics import corpus_kind, load_topics
        topic = next(t for t in load_topics() if t.id == args.topic)
        corpus = TopicCorpus.load(TopicCorpus.path_for(topic.id, corpus_kind(topic)))
        ctx = ResearchContext(search=FixtureSearch(corpus), reader=None, **common)
        ctx.reader = FixtureReader(corpus, ctx.guard)
        return ctx, [], None
    if settings.tavily_api_key is None:
        raise MissingKey("live runs need TAVILY_API_KEY in services/agent/.env")
    key = settings.tavily_api_key.get_secret_value()
    ctx = ResearchContext(search=TavilySearch(key), reader=None, **common)
    http, ncbi = HttpReader(ctx.guard, settings), NcbiReader(ctx.guard, settings)
    tavily = TavilyExtractReader(key, settings.page_max_chars)
    ctx.reader = RoutingReader(ncbi, FallbackReader(http, tavily))
    return ctx, [http.aclose, ncbi.aclose], tavily


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("objective", nargs="?", help="what to research (live web)")
    parser.add_argument("--topic", help="replay a recorded eval topic instead (no Tavily credits)")
    parser.add_argument("--depth", choices=list(DEPTH_LIMITS), help="quick, standard or deep (default: quick)")
    parser.add_argument("--instructions", help="extra guidance for the planner")
    parser.add_argument("--dry-run", action="store_true", help="print the most this run can spend, then stop")
    parser.add_argument("--verbose", action="store_true", help="also print every model call")
    args = parser.parse_args(argv)
    if bool(args.objective) == bool(args.topic):
        parser.error("give an objective (live) or --topic (replay), not both")

    objective, depth = args.objective, args.depth or "quick"
    if args.topic:
        from evaluation.topics import load_topics
        topic = next((t for t in load_topics() if t.id == args.topic), None)
        if topic is None:
            parser.error(f"unknown topic {args.topic}")
        objective, depth = topic.objective, args.depth or topic.depth
    live = not args.topic
    most = ceiling(depth, live)
    print(f"{'Live web' if live else 'Replay of ' + args.topic} · depth {depth}\n{objective}\n"
          f"At most: {most['flash_calls']} Flash calls (usually 2), {most['flash_lite_calls']} Flash-Lite calls, "
          f"{most['tavily_credits']} Tavily credits")
    if args.dry_run:
        return 0

    settings = get_settings()
    events = EventLog(listener=Printer(verbose=args.verbose))
    ctx, closers, tavily = build_context(args, settings, events)
    out_dir = run_dir(objective)

    async def go() -> dict:
        try:
            return await execute(objective, depth, ctx, out_dir, live=live, instructions=args.instructions,
                                 tavily=tavily)
        finally:
            for close in closers:
                await close()

    summary = asyncio.run(go())
    flush()
    print(json.dumps({k: v for k, v in summary.items() if k != "errors"}, indent=2))
    print(f"Saved to {out_dir.relative_to(Path.cwd()) if out_dir.is_relative_to(Path.cwd()) else out_dir}")
    return 0 if summary["status"] == "completed" else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
