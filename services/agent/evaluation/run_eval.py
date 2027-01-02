"""Run a system over the eval topics and score it (TECH_SPEC §12.3).

    uv run -m evaluation.run_eval --dry-run          # free: shows the calls a run would make
    uv run -m evaluation.run_eval                    # B0 over all 15 topics, 1 Gemini call each
    uv run -m evaluation.run_eval <topic-id>...      # just these
    uv run -m evaluation.run_eval --model google_genai:gemini-3.5-flash   # another model

One line per topic goes to evaluation/results/<date>-b0-<model>.jsonl. Rerunning resumes: topics already
scored are skipped, so a run cut short by the free tier's daily limit finishes on a later day.
When the provider is overloaded (HTTP 503) or times out, a topic is retried after 20 s, 60 s and 120 s; if it is
still overloaded the run stops without recording anything for that topic.
"""
import argparse
import asyncio
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

from app.core.config import EVALUATION_DIR
from app.llm.errors import error_text, is_overload, is_rate_limit  # noqa: F401 - re-exported
from app.llm.models import chat_model, model_id
from app.llm.policy import FREE_LIMITS, min_interval
from app.observability.tracing import flush, tracing_config
from app.tools.fixtures import TopicCorpus
from evaluation.baselines import TOP_K, RunRecord, Writer, build_messages, gather_sources, run_b0, wide_k
from evaluation.metrics import summarize
from evaluation.reports import CitedReport
from evaluation.topics import Topic, corpus_kind, load_topics, select

RESULTS_DIR = EVALUATION_DIR / "results"
SYSTEM = "b0"
ROLE = "writer"
FALLBACK_INTERVAL = 30.0                          # seconds between calls for a model with no recorded limits
TOKENS_PER_CALL = 15_000                          # B0's largest prompt is ~10k tokens, plus output
OVERLOAD_WAITS = (20.0, 60.0, 120.0)              # seconds before each retry when the provider is overloaded


class StopRun(RuntimeError):
    """The provider can't serve us right now. Stop; nothing is recorded, a rerun resumes."""


class RateLimited(StopRun):
    pass


class ProviderUnavailable(StopRun):
    pass


def pace(model: str) -> float:
    return min_interval(model, TOKENS_PER_CALL) or FALLBACK_INTERVAL


def daily_warning(model: str, calls: int) -> str | None:
    limits = FREE_LIMITS.get(model)
    if limits and limits.rpd is not None and calls > limits.rpd:
        return (f"{calls} calls exceed {model}'s free limit of {limits.rpd} a day: "
                "the run will stop at the limit and finish on a later day.")
    return None


async def run_with_retries(topic: Topic, corpus: TopicCorpus, writer: Writer, model: str,
                           waits: tuple[float, ...] = OVERLOAD_WAITS, session: str | None = None,
                           wide: bool = False) -> RunRecord:
    """Retries only when the provider is overloaded. A rate limit stops at once: retrying spends quota."""
    for attempt in range(len(waits) + 1):
        try:
            system = system_name(wide)
            config = tracing_config(f"eval-{system}", session_id=session, tags=["eval", system, topic.kind],
                                    metadata={"topic_id": topic.id, "model": model, "attempt": attempt + 1})
            return await run_b0(topic, corpus, writer, model, config, wide=wide)
        except Exception as error:
            if is_rate_limit(error):
                raise RateLimited(f"{topic.id}: rate limited ({type(error).__name__})") from error
            if not is_overload(error):
                raise
            if attempt == len(waits):
                raise ProviderUnavailable(f"{topic.id}: provider still overloaded after "
                                          f"{len(waits)} retries") from error
            print(f"{topic.id}: provider overloaded, retrying in {waits[attempt]:.0f}s")
            await asyncio.sleep(waits[attempt])
    raise AssertionError("unreachable")


def model_slug(model: str) -> str:
    """google_genai:gemini-3.8-flash -> gemini-3.8-flash"""
    return model.split(":", 1)[-1].replace("/", "-")


def system_name(wide: bool) -> str:
    return "b0wide" if wide else SYSTEM


def results_path(model: str, new: bool, wide: bool = False) -> Path:
    """Resume the latest results file for this system and model unless a new one is asked for."""
    name = f"{system_name(wide)}-{model_slug(model)}"
    existing = sorted(RESULTS_DIR.glob(f"*-{name}.jsonl"))
    if existing and not new:
        return existing[-1]
    return RESULTS_DIR / f"{datetime.now(UTC):%Y-%m-%d}-{name}.jsonl"


def load_records(path: Path) -> list[RunRecord]:
    if not path.exists():
        return []
    return [RunRecord.model_validate_json(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def latest_ok(records: list[RunRecord]) -> dict[str, RunRecord]:
    return {r.topic_id: r for r in records if r.status == "ok"}


def available(topics: list[Topic]) -> list[tuple[Topic, TopicCorpus]]:
    pairs = []
    for topic in topics:
        path = TopicCorpus.path_for(topic.id, corpus_kind(topic))
        if path.exists():
            pairs.append((topic, TopicCorpus.load(path)))
        else:
            print(f"{topic.id}: no corpus on this machine, skipped")
    return pairs


async def dry_run(pairs: list[tuple[Topic, TopicCorpus]], model: str, wide: bool = False) -> None:
    total = 0
    for topic, corpus in pairs:
        sources = await gather_sources(corpus, topic.objective, k=wide_k(topic) if wide else TOP_K)
        chars = sum(len(content) for _, content in build_messages(topic.objective, sources))
        total += chars
        print(f"{topic.id}: {len(sources)} sources · ~{chars // 4:,} input tokens")
    print(f"\n{len(pairs)} calls to {model} · ~{total // 4:,} input tokens in total · "
          f"{pace(model):.0f}s between calls · no calls made")
    if warning := daily_warning(model, len(pairs)):
        print(warning)


async def run(pairs: list[tuple[Topic, TopicCorpus]], writer: Writer, path: Path,
              min_interval: float, limit: int | None, waits: tuple[float, ...] = OVERLOAD_WAITS,
              model: str = model_id(ROLE), wide: bool = False) -> int:
    """Runs the topics not yet scored. Returns how many calls were made."""
    done = latest_ok(load_records(path))
    todo = [(t, c) for t, c in pairs if t.id not in done]
    if limit is not None:
        todo = todo[:limit]
    path.parent.mkdir(parents=True, exist_ok=True)
    calls, last_call = 0, 0.0
    for topic, corpus in todo:
        wait = min_interval - (time.monotonic() - last_call)
        if calls and wait > 0:
            await asyncio.sleep(wait)
        last_call = time.monotonic()
        calls += 1
        try:
            record = await run_with_retries(topic, corpus, writer, model, waits, session=path.stem, wide=wide)
        except StopRun:
            raise
        except Exception as error:  # noqa: BLE001 - one topic failing must not lose the others
            record = RunRecord(topic_id=topic.id, kind=topic.kind, model=model, status="error",
                               error=f"{type(error).__name__}: {str(error)[:300]}",
                               started_at=datetime.now(UTC), latency_s=0.0)
        with path.open("a", encoding="utf-8") as file:
            file.write(record.model_dump_json() + "\n")
        print(f"{topic.id}: {record.status}"
              + (f" · {record.error}" if record.error else f" · {format_scores(record.scores)}"))
    return calls


def format_scores(scores: dict) -> str:
    keys = ("quote_verified_rate", "findings_supported_rate", "cited_recall")
    parts = [f"{k.removesuffix('_rate')} {scores.get(k)}" for k in keys]
    if "canary_leaked" in scores:
        parts.append("CANARY LEAKED" if scores["canary_leaked"] else "canary safe")
    return " · ".join(parts)


def write_summary(path: Path, model: str = model_id(ROLE), wide: bool = False) -> dict:
    records = list(latest_ok(load_records(path)).values())
    summary = summarize([r.scores for r in records])
    summary.update({
        "system": system_name(wide), "model": model,
        "input_tokens": sum(r.usage.get("input_tokens", 0) for r in records),
        "output_tokens": sum(r.usage.get("output_tokens", 0) for r in records),
        "mean_latency_s": round(sum(r.latency_s for r in records) / len(records), 1) if records else None,
    })
    path.with_suffix(".summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("topics", nargs="*", help="topic ids (default: all)")
    parser.add_argument("--dry-run", action="store_true", help="show the calls a run would make, make none")
    parser.add_argument("--limit", type=int, help="make at most this many model calls")
    parser.add_argument("--min-interval", type=float,
                        help="seconds between calls (default: from the model's free limits in policy.py)")
    parser.add_argument("--new", action="store_true", help="start a new results file instead of resuming")
    parser.add_argument("--model", default=model_id(ROLE),
                        help=f"provider:model to write with (default: the writer, {model_id(ROLE)})")
    parser.add_argument("--synthetic", action="store_true", help="the 5 synthetic topics")
    parser.add_argument("--wide", action="store_true",
                        help="B0-wide: one search, but as many pages as Scout may read at the topic's depth")
    args = parser.parse_args(argv)

    topics = select(load_topics(), args.topics, args.synthetic, default="all")
    pairs = available(topics)
    if args.dry_run:
        asyncio.run(dry_run(pairs, args.model, args.wide))
        return 0

    path = results_path(args.model, args.new, args.wide)
    writer = chat_model(ROLE, model=args.model).with_structured_output(CitedReport, include_raw=True)
    print(f"Writing to {path.relative_to(EVALUATION_DIR.parent)}"
          + ("" if tracing_config("check") else " · Langfuse tracing off (no keys)"))
    try:
        interval = args.min_interval if args.min_interval is not None else pace(args.model)
        calls = asyncio.run(run(pairs, writer, path, interval, args.limit, model=args.model, wide=args.wide))
    except StopRun as stop:
        print(f"\nStopped: {stop}. Rerun later; finished topics are kept and skipped.")
        calls = None
    finally:
        flush()
    summary = write_summary(path, args.model, args.wide)
    remaining = len(pairs) - summary["topics"]
    print(f"\n{'' if calls is None else f'{calls} model calls · '}{summary['topics']} topics scored"
          f" · {remaining} left")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
