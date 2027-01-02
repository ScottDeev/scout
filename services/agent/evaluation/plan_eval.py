"""Step 1.1 check: do the planner's starting queries reach more of the evidence than one search?

    uv run -m evaluation.plan_eval --dry-run        # free: lists the calls
    uv run -m evaluation.plan_eval                  # 1 planner call per real topic (2 if a retry is needed)

For each real topic, the planner writes a plan. Its starting queries are then replayed against the
recorded corpus (no Tavily credits) and scored with the same measure as B0's retrieved recall: the share
of must-find claims whose evidence page shows up, readable, in the top 5 results of some query.

Three query sets are compared on the same corpus, all computed in code:
- objective: one search with the topic's objective (what B0 does)
- seed: the 6 hand-written queries the corpus was recorded with (a human reference)
- plan: the planner's starting queries, after code applied the search budget

This measures the plan's queries only. The agent will also search again and read pages; that is
measured in Phase 2. Results: evaluation/results/plans/<date>-plan-<model>.jsonl
"""
import argparse
import asyncio
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel

from app.agent.plan import PlanError, PlanResult, make_plan
from app.llm.models import chat_model, model_id
from app.observability.tracing import flush, tracing_config
from app.tools.fixtures import FixtureSearch, TopicCorpus
from app.tools.urls import canonicalize
from evaluation.metrics import ratio
from evaluation.run_eval import (
    OVERLOAD_WAITS,
    ProviderUnavailable,
    RateLimited,
    StopRun,
    available,
    daily_warning,
    is_overload,
    is_rate_limit,
    model_slug,
    pace,
)
from evaluation.topics import Topic, load_topics, select

RESULTS_DIR = Path(__file__).parent / "results" / "plans"
ROLE = "planner"
TOP_K = 5


class PlanRecord(BaseModel):
    topic_id: str
    model: str
    status: str                       # ok | error
    error: str | None = None
    started_at: datetime
    latency_s: float
    plan: PlanResult | None = None
    scores: dict[str, float | int] = {}


async def query_recall(topic: Topic, corpus: TopicCorpus, queries: list[str], k: int = TOP_K) -> float:
    """Share of must-find claims with an evidence page that is readable and in some query's top k."""
    search = FixtureSearch(corpus)
    found: set[str] = set()
    for query in queries:
        for result in await search.search(query, max_results=k):
            url = canonicalize(result.url)
            page = corpus.pages.get(url)
            if page is not None and page.status == "ok":
                found.add(url)
    claim_urls = [{canonicalize(e.url) for e in item.evidence} for item in topic.must_find]
    return ratio(sum(bool(urls & found) for urls in claim_urls), len(claim_urls))


async def score_plan(topic: Topic, corpus: TopicCorpus, plan: PlanResult) -> dict[str, float | int]:
    plan_queries = [query for question in plan.questions for query in question.queries]
    return {
        "questions": len(plan.questions),
        "plan_queries": len(plan_queries),
        "objective_recall": await query_recall(topic, corpus, [topic.objective]),
        "seed_recall": await query_recall(topic, corpus, topic.seed_queries),
        "plan_recall": await query_recall(topic, corpus, plan_queries),
    }


async def plan_with_retries(topic: Topic, model: str, waits: tuple[float, ...] = OVERLOAD_WAITS,
                            planner=None) -> PlanResult:
    """Retries only on overload; a rate limit stops the run (retrying would spend the daily quota)."""
    planner = planner or chat_model(ROLE, model=model)
    for attempt in range(len(waits) + 1):
        config = tracing_config("plan-eval", session_id=f"plan-eval-{model_slug(model)}",
                                tags=["eval", "plan"], metadata={"topic_id": topic.id, "attempt": attempt + 1})
        try:
            return await make_plan(planner, topic.objective, topic.depth, config=config)
        except PlanError:
            raise
        except Exception as error:
            if is_rate_limit(error):
                raise RateLimited(f"{topic.id}: rate limited ({type(error).__name__})") from error
            if not is_overload(error):
                raise
            if attempt == len(waits):
                raise ProviderUnavailable(f"{topic.id}: provider still overloaded after {len(waits)} retries") \
                    from error
            print(f"{topic.id}: provider overloaded, retrying in {waits[attempt]:.0f}s")
            await asyncio.sleep(waits[attempt])
    raise AssertionError("unreachable")


def results_path(model: str, new: bool = False) -> Path:
    existing = sorted(RESULTS_DIR.glob(f"*-plan-{model_slug(model)}.jsonl"))
    if existing and not new:
        return existing[-1]
    return RESULTS_DIR / f"{datetime.now(UTC):%Y-%m-%d}-plan-{model_slug(model)}.jsonl"


def load_records(path: Path) -> list[PlanRecord]:
    if not path.exists():
        return []
    return [PlanRecord.model_validate_json(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def summarize(records: list[PlanRecord]) -> dict:
    ok = list({r.topic_id: r for r in records if r.status == "ok"}.values())
    mean = lambda key: round(sum(r.scores[key] for r in ok) / len(ok), 3) if ok else 0.0  # noqa: E731
    return {"topics": len(ok), "objective_recall": mean("objective_recall"), "seed_recall": mean("seed_recall"),
            "plan_recall": mean("plan_recall"), "mean_questions": mean("questions"),
            "mean_plan_queries": mean("plan_queries"),
            "retries": sum(r.plan.attempts - 1 for r in ok if r.plan),
            "input_tokens": sum(r.plan.input_tokens for r in ok if r.plan),
            "output_tokens": sum(r.plan.output_tokens for r in ok if r.plan)}


def format_scores(s: dict) -> str:
    return (f"{s['questions']} questions · {s['plan_queries']} queries · recall: objective "
            f"{s['objective_recall']:.2f} · seed {s['seed_recall']:.2f} · plan {s['plan_recall']:.2f}")


async def run(topics: list[Topic], model: str, path: Path, interval: float, planner=None,
              waits: tuple[float, ...] = OVERLOAD_WAITS) -> list[PlanRecord]:
    done = {r.topic_id for r in load_records(path) if r.status == "ok"}
    pairs = [(t, c) for t, c in available(topics) if t.id not in done]
    path.parent.mkdir(parents=True, exist_ok=True)
    for index, (topic, corpus) in enumerate(pairs):
        if index:
            await asyncio.sleep(interval)
        started, clock = datetime.now(UTC), time.monotonic()
        try:
            plan = await plan_with_retries(topic, model, waits, planner)
            record = PlanRecord(topic_id=topic.id, model=model, status="ok", started_at=started,
                                latency_s=round(time.monotonic() - clock, 1), plan=plan,
                                scores=await score_plan(topic, corpus, plan))
            print(f"{topic.id}: ok · {format_scores(record.scores)}")
        except StopRun as stop:
            print(f"\nStopped: {stop} Rerun later; finished topics are kept and skipped.")
            break
        except Exception as error:  # noqa: BLE001 - kept as a result so it can be inspected
            record = PlanRecord(topic_id=topic.id, model=model, status="error", started_at=started,
                                latency_s=round(time.monotonic() - clock, 1),
                                error=f"{type(error).__name__}: {str(error)[:300]}")
            print(f"{topic.id}: error · {record.error}")
        with path.open("a", encoding="utf-8") as file:
            file.write(record.model_dump_json() + "\n")
    return load_records(path)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("topics", nargs="*", help="topic ids (default: all real topics)")
    parser.add_argument("--model", default=model_id(ROLE))
    parser.add_argument("--limit", type=int)
    parser.add_argument("--new", action="store_true", help="start a new results file")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--synthetic", action="store_true", help="the 5 synthetic topics")
    args = parser.parse_args(argv)

    # Real topics by default; synthetic ones when named.
    topics = select(load_topics(), args.topics, args.synthetic)
    path = results_path(args.model, args.new)
    done = {r.topic_id for r in load_records(path) if r.status == "ok"}
    todo = [t for t in topics if t.id not in done][:args.limit]
    print(f"{len(todo)} planner calls to {args.model} (one more per topic only if an answer is unusable)")
    if warning := daily_warning(args.model, len(todo)):
        print(warning)
    if args.dry_run:
        for topic in todo:
            print(f"  {topic.id} ({topic.depth})")
        return 0
    print(f"Writing to {path.relative_to(Path(__file__).parent.parent)}")
    records = asyncio.run(run(todo, args.model, path, pace(args.model)))
    flush()
    summary = summarize(records)
    path.with_suffix(".summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(f"\n{summary['topics']} topics planned\n{json.dumps(summary, indent=2)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
