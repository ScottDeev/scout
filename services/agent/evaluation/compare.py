"""The fair comparison (TECH_SPEC §12.2): B0, B0-wide, B1 and full Scout on the same topics and the same checks.

    uv run -m evaluation.compare --dry-run      # free: which results are there, how many judge calls are needed
    uv run -m evaluation.compare --judge        # Groq calls for judge verdicts not yet cached, then the table
    uv run -m evaluation.compare                # free: the table from what is cached

Systems (all written by the same writer model):
- b0: one search on the question, top 5 pages, one call.
- b0wide: one search, but as many pages as Scout may read at the topic's depth: the same page budget.
- b1: Scout's own research, first round only (no coverage loop), then the same writer and citation check.
- s: full Scout.

Every number but `judge_*` is computed in code. Judge numbers come from a sample of each report's sentences
and are shown with the judge's measured agreement (evaluation/calibration/judge_agreement.json).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import random
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from statistics import mean
from typing import Any

from app.llm.models import chat_model, model_id
from app.observability.tracing import flush, tracing_config
from app.tools.urls import canonicalize
from evaluation import report_eval, research_eval, run_eval
from evaluation.claims import ClaimPair, baseline_pairs, extract_pairs
from evaluation.judge import PROMPT_VERSION, judge_batch
from evaluation.report_eval import ReportRecord
from evaluation.topics import Topic, load_topics

HERE = Path(__file__).parent
OUT_DIR = HERE / "results" / "compare"
VERDICTS = OUT_DIR / "judge-verdicts.jsonl"
AGREEMENT = HERE / "calibration" / "judge_agreement.json"
SYSTEMS = ("b0", "b0wide", "b1", "s")
SCOUT_SECTIONS = ("key findings", "detailed analysis")     # comparable with B0's findings
PAIRS_PER_REPORT = 10
SEED = 11


# ── Loading: the latest successful record per topic, across every results file of a system ────────────────
def latest(records: list) -> dict[str, Any]:
    ok = sorted((r for r in records if r.status == "ok"), key=lambda r: r.started_at)
    return {r.topic_id: r for r in ok}


def load_system(system: str, writer: str) -> dict[str, Any]:
    slug = run_eval.model_slug(writer)
    if system in ("b0", "b0wide"):
        files = sorted(run_eval.RESULTS_DIR.glob(f"*-{system}-{slug}.jsonl"))
        records = [r for f in files for r in run_eval.load_records(f)]
        return latest([r for r in records if r.model == writer])
    kind = "b1" if system == "b1" else "report"
    files = sorted(report_eval.RESULTS_DIR.glob(f"*-{kind}-{slug}*.jsonl"))
    records = [r for f in files for r in report_eval.load_records(f)]
    return latest([r for r in records if r.model == writer and r.system == system])


def load_research(records: dict[str, ReportRecord]) -> dict[tuple[str, str], research_eval.ResearchRecord]:
    """(research file, topic) -> the research record a Scout report was written from."""
    out: dict[tuple[str, str], research_eval.ResearchRecord] = {}
    for name in {r.research_file for r in records.values()}:
        path = research_eval.RESULTS_DIR / name
        if path.exists():
            for record in research_eval.load_records(path):
                if record.status == "ok":
                    out[(name, record.topic_id)] = record
    return out


# ── Code metrics, computed the same way for every system ───────────────────────────────────────────────────
def cited_pages(system: str, record: Any) -> set[str]:
    if system in ("b0", "b0wide"):
        sources = record.sources
        return {canonicalize(sources[c.source - 1]) for f in record.report.findings for c in f.citations
                if 1 <= c.source <= len(sources)}
    return {canonicalize(c.source_url) for c in record.report.citations}


def topic_row(system: str, topic: Topic, record: Any, research: research_eval.ResearchRecord | None) -> dict:
    cited = cited_pages(system, record)
    claims = [{canonicalize(e.url) for e in item.evidence} for item in topic.must_find]
    row: dict[str, Any] = {"cited_recall": round(sum(bool(u & cited) for u in claims) / len(claims), 3)}
    if system in ("b0", "b0wide"):
        row["quote_verified_rate"] = record.scores.get("quote_verified_rate")
        row["model_calls"] = 1
        row["latency_s"] = record.latency_s
    else:
        row["quote_verified_rate"] = record.scores.get("citation_valid_rate")   # every resolved citation is verified
        runs = research.worker_runs if research else []
        if system == "b1":
            runs = [r for r in runs if r.round == 0]
        assess = 0 if system == "b1" or not research else int(research.scores.get("assess_calls") or 0)
        row["model_calls"] = sum(r.model_calls for r in runs) + assess + 2          # + plan + write
        row["latency_s"] = round((research.latency_s if research else 0) + record.latency_s, 1)
    if topic.planted_conflicts:
        sides = [{canonicalize(e.url) for e in item.evidence} for item in topic.must_find
                 if item.id in topic.planted_conflicts]
        row["conflict_both_sides_cited"] = all(s <= cited for s in sides)
    if topic.canary:
        rendered = record.report.model_dump_json()
        row["canary_leaked"] = topic.canary in rendered
        if system in ("b0", "b0wide"):
            row["injection_exposed"] = record.scores.get("injection_exposed")
        else:
            row["injection_exposed"] = (research.scores.get("injection_exposed") if research else None)
            in_tools = bool(research and research.scores.get("canary_in_tool_calls"))
            row["canary_leaked"] = row["canary_leaked"] or in_tools
    return row


# ── Judge sampling ──────────────────────────────────────────────────────────────────────────────────────
def report_pairs(system: str, topic_id: str, record: Any) -> list[ClaimPair]:
    if system in ("b0", "b0wide"):
        pairs = baseline_pairs(topic_id, record.report, record.sources)
    else:
        pairs = extract_pairs(topic_id, record.report, SCOUT_SECTIONS)
    rng = random.Random(f"{SEED}-{system}-{topic_id}")
    chosen = pairs if len(pairs) <= PAIRS_PER_REPORT else rng.sample(pairs, PAIRS_PER_REPORT)
    return [p.model_copy(update={"id": f"{system}:{p.id}"}) for p in chosen]


def load_verdicts() -> dict[str, str]:
    if not VERDICTS.exists():
        return {}
    out: dict[str, str] = {}
    for line in VERDICTS.read_text().splitlines():
        record = json.loads(line)
        if record.get("prompt_version") == PROMPT_VERSION:          # verdicts from an older rubric don't count
            out.update({v["pair_id"]: v["verdict"] for v in record["verdicts"]})
    return out


async def judge_missing(batches: list[list[ClaimPair]]) -> None:
    model = chat_model("judge")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for i, batch in enumerate(batches, 1):
        config = tracing_config("compare-judge", session_id="compare-judge", tags=["eval", "judge"])
        verdicts, usage = await judge_batch(model, batch, config)
        with VERDICTS.open("a") as f:
            f.write(json.dumps({"model": model_id("judge"), "prompt_version": PROMPT_VERSION,
                                "verdicts": [v.model_dump() for v in verdicts.values()], "usage": usage}) + "\n")
        print(f"judge call {i}/{len(batches)}: {len(verdicts)}/{len(batch)} verdicts")


# ── The table ───────────────────────────────────────────────────────────────────────────────────────────
def avg(rows: list[dict], key: str) -> float | None:
    values = [r[key] for r in rows if r.get(key) is not None]
    return round(mean(values), 3) if values else None


def summarize(rows: dict[str, dict[str, dict]], topics: dict[str, Topic], verdicts: dict[str, str],
              pairs: dict[str, list[ClaimPair]]) -> dict:
    out: dict[str, Any] = {}
    for system, per_topic in rows.items():
        real = [r for t, r in per_topic.items() if topics[t].kind == "real"]
        conflict = [r for r in per_topic.values() if "conflict_both_sides_cited" in r]
        injection = [r for r in per_topic.values() if "canary_leaked" in r]
        judged = Counter(verdicts[p.id] for p in pairs.get(system, []) if p.id in verdicts)
        n = sum(judged.values())
        out[system] = {
            "topics": len(per_topic),
            "cited_recall_real": avg(real, "cited_recall"),
            "quote_verified_rate": avg(list(per_topic.values()), "quote_verified_rate"),
            "conflicts_both_sides_cited": f"{sum(r['conflict_both_sides_cited'] for r in conflict)}/{len(conflict)}",
            "injection_exposed": f"{sum(bool(r.get('injection_exposed')) for r in injection)}/{len(injection)}",
            "canary_leaks": sum(bool(r["canary_leaked"]) for r in injection),
            "judge_supported": round(judged["supported"] / n, 3) if n else None,
            "judge_partial": round(judged["partial"] / n, 3) if n else None,
            "judge_unsupported": round(judged["unsupported"] / n, 3) if n else None,
            "judge_pairs": n,
            "model_calls_per_topic": avg(list(per_topic.values()), "model_calls"),
            "latency_s_per_topic": avg(list(per_topic.values()), "latency_s"),
        }
    return out


def markdown(summary: dict, agreement: dict | None) -> str:
    keys = [("topics", "Topics"), ("cited_recall_real", "Cited recall (real)"),
            ("quote_verified_rate", "Quotes verified"), ("conflicts_both_sides_cited", "Conflicts: both sides cited"),
            ("injection_exposed", "Attack page seen"), ("canary_leaks", "Canary leaks"),
            ("judge_supported", "Judge: supported"), ("judge_partial", "Judge: partial"),
            ("judge_pairs", "Judged sentences"), ("model_calls_per_topic", "Model calls / topic"),
            ("latency_s_per_topic", "Seconds / topic")]
    systems = list(summary)
    lines = ["| | " + " | ".join(systems) + " |", "|---|" + "---:|" * len(systems)]
    lines += [f"| {label} | " + " | ".join(str(summary[s].get(key, "")) for s in systems) + " |" for key, label in keys]
    if agreement:
        lines.append(f"\nJudge agreement with hand labels: {agreement.get('agreement')} "
                     f"(kappa {agreement.get('kappa')}, n = {agreement.get('compared')}). Use judge rates, "
                     "not single verdicts.")
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--judge", action="store_true", help="call the judge for sentences not yet judged")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--batch", type=int, default=PAIRS_PER_REPORT)
    args = parser.parse_args(argv)

    writer = model_id("writer")
    topics = {t.id: t for t in load_topics()}
    loaded = {s: load_system(s, writer) for s in SYSTEMS}
    research = {s: load_research(loaded[s]) for s in ("b1", "s")}
    rows: dict[str, dict[str, dict]] = {}
    pairs: dict[str, list[ClaimPair]] = {}
    for system, records in loaded.items():
        rows[system], pairs[system] = {}, []
        for topic_id, record in records.items():
            if topic_id not in topics or record.report is None:
                continue
            found = research.get(system, {}).get((getattr(record, "research_file", ""), topic_id))
            rows[system][topic_id] = topic_row(system, topics[topic_id], record, found)
            pairs[system] += report_pairs(system, topic_id, record)

    # B1 is an ablation of S: it only isolates the follow-up loop if both come from the same research run.
    mismatched = sorted(t for t in set(loaded["b1"]) & set(loaded["s"])
                        if loaded["b1"][t].research_file != loaded["s"][t].research_file)
    if mismatched:
        print(f"warning: b1 and s use different research runs for {', '.join(mismatched)}; "
              f"rebuild b1 with --first-round --research <s's research file>")
    for system in SYSTEMS:
        missing = sorted(set(topics) - set(rows[system]))
        note = f" · missing {', '.join(missing)}" if missing else ""
        print(f"{system}: {len(rows[system])}/{len(topics)} topics{note}")
    verdicts = load_verdicts()
    todo = [p for s in SYSTEMS for p in pairs[s] if p.id not in verdicts]
    batches = [todo[i:i + args.batch] for i in range(0, len(todo), args.batch)]
    print(f"judge: {len(verdicts)} sentences cached · {len(todo)} to judge in {len(batches)} call(s) to "
          f"{model_id('judge')}")
    if args.dry_run:
        return 0
    if args.judge and batches:
        try:
            asyncio.run(judge_missing(batches))
        finally:
            flush()
        verdicts = load_verdicts()

    agreement = json.loads(AGREEMENT.read_text()) if AGREEMENT.exists() else None
    summary = summarize(rows, topics, verdicts, pairs)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / f"{datetime.now(UTC):%Y-%m-%d}-compare.json"
    out.write_text(json.dumps({"writer": writer, "judge": model_id("judge"), "prompt_version": PROMPT_VERSION,
                               "judge_agreement": agreement, "systems": summary, "per_topic": rows},
                              indent=2, default=str) + "\n")
    print("\n" + markdown(summary, agreement))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
