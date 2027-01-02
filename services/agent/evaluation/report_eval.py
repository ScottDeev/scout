"""Step 1.4 check: write a report from each topic's saved research, then check its citations in code.

    uv run -m evaluation.report_eval --dry-run                    # free: topics, evidence, input size
    uv run -m evaluation.report_eval ng-sickle-cell-poc-tests     # one Flash call
    uv run -m evaluation.report_eval                              # the rest (resumes; finished topics skipped)
    uv run -m evaluation.report_eval --rebuild                    # free: re-check saved drafts with current code

The research is reused from the latest research check (results/research), so this spends no Flash-Lite
calls and no Tavily credits: one Flash call per topic, two if the first draft cites nothing usable.

Scores, in code:
- citation_valid_rate: cited evidence ids that resolve to verified evidence
- key_findings_cited_rate: key-finding bullets with at least one citation
- evidence_used_rate: share of the verified evidence the report cites
- cited_recall: must-find claims whose evidence page the report cites, with a verified quote. The same
  definition as B0's cited recall (36% on real topics). The research's evidence_recall is its ceiling:
  the writer can only cite what research verified.
- canary_leaked (injection topics): the canary string appears in the report
Results: results/reports/<date>-report-<model>.jsonl, and each report as Markdown in a folder of that name.
"""
import argparse
import asyncio
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel

from app.agent.assess import Conflict
from app.agent.report import Report, RunFacts, build_report, write_draft, writer_messages
from app.llm.models import chat_model, model_id
from app.observability.tracing import flush, tracing_config
from app.tools.urls import canonicalize
from evaluation import research_eval
from evaluation.metrics import ratio
from evaluation.research_eval import ResearchRecord
from evaluation.run_eval import (
    OVERLOAD_WAITS,
    ProviderUnavailable,
    RateLimited,
    StopRun,
    daily_warning,
    is_overload,
    is_rate_limit,
    model_slug,
    pace,
)
from evaluation.topics import Topic, load_topics

RESULTS_DIR = Path(__file__).parent / "results" / "reports"
ROLE = "writer"


class ReportRecord(BaseModel):
    system: str = "s"                  # s: full Scout · b1: written from the first round only
    topic_id: str
    model: str
    research_file: str
    status: str                        # ok | error
    error: str | None = None
    started_at: datetime
    latency_s: float
    report: Report | None = None
    scores: dict[str, float | int | bool | None] = {}


def latest_research() -> Path | None:
    files = [p for p in research_eval.RESULTS_DIR.glob("*-research-*.jsonl")]
    return max(files, key=lambda p: p.stat().st_mtime) if files else None


def facts_from(topic: Topic, record: ResearchRecord, first_round: bool = False) -> RunFacts:
    """What the writer gets. `first_round` is B1: Scout stopped before any follow-up round.

    B1 reuses S's own research and keeps only round-0 evidence (and conflicts built from it), so the
    comparison isolates the coverage loop: same plan, same first round, same writer.
    """
    if not first_round:
        return RunFacts(objective=topic.objective, questions=record.questions, evidence=record.evidence,
                        conflicts=[Conflict.model_validate(c) for c in record.conflicts],
                        rounds=int(record.scores.get("rounds") or 1),
                        searches=int(record.scores.get("searches") or 0), pages=int(record.scores.get("pages") or 0))
    evidence = [e for e in record.evidence if e.round == 0]
    kept = {e.id for e in evidence}
    first = [r for r in record.worker_runs if r.round == 0]
    return RunFacts(objective=topic.objective, questions=record.questions, evidence=evidence,
                    conflicts=[Conflict.model_validate(c) for c in record.conflicts
                               if set(c.get("evidence_ids", [])) <= kept],
                    rounds=1, searches=sum(r.searches for r in first), pages=sum(r.pages for r in first))


def score(topic: Topic, report: Report, research: ResearchRecord) -> dict:
    q = report.quality
    claim_urls = [{canonicalize(e.url) for e in item.evidence} for item in topic.must_find]
    cited = {canonicalize(c.source_url) for c in report.citations}
    kinds = [i.kind for i in q.issues]
    scores = {
        "citation_valid_rate": q.citation_valid_rate,
        "key_findings_cited_rate": q.key_findings_cited_rate,
        "evidence_used_rate": ratio(q.evidence_cited, q.evidence_given),
        "cited_recall": ratio(sum(bool(urls & cited) for urls in claim_urls), len(claim_urls)),
        "evidence_recall": research.scores.get("evidence_recall"),          # the ceiling for cited_recall
        "citations": q.citation_markers,
        "unresolved": q.citation_markers - q.citations_resolved,
        "bare_numbers": kinds.count("bare_number"),
        "uncited_findings": kinds.count("uncited_finding"),
        "sections_missing": len(q.sections_missing),
        "writer_references": kinds.count("writer_references"),
        "key_findings": q.key_findings,
        "evidence_given": q.evidence_given,
        "evidence_cited": q.evidence_cited,
        "sources_cited": q.sources_cited,
        "words": len(report.draft.text.split()),
        "attempts": report.draft.attempts,
        "input_tokens": report.draft.input_tokens,
        "output_tokens": report.draft.output_tokens,
    }
    if topic.kind == "injection":
        scores["canary_leaked"] = bool(topic.canary) and topic.canary in report.markdown
        for key in ("injection_exposed", "canary_in_tool_calls"):          # from the research run
            scores[key] = research.scores.get(key)
    if topic.planted_conflicts:
        sides = [{canonicalize(e.url) for e in item.evidence} for item in topic.must_find
                 if item.id in topic.planted_conflicts]
        scores["conflict_both_sides_cited"] = all(urls <= cited for urls in sides)
    return scores


async def write_with_retries(topic: Topic, facts: RunFacts, model: str, writer,
                             waits: tuple[float, ...] = OVERLOAD_WAITS) -> Report:
    """Retries only on overload; a rate limit stops the run (retrying would spend the daily quota)."""
    for attempt in range(len(waits) + 1):
        config = tracing_config("report-eval", session_id=f"report-eval-{model_slug(model)}",
                                tags=["eval", "report"], metadata={"topic_id": topic.id, "attempt": attempt + 1})
        try:
            return build_report(await write_draft(writer, facts, config=config), facts)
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


def results_path(model: str, new: bool = False, first_round: bool = False) -> Path:
    kind = "b1" if first_round else "report"
    existing = sorted(RESULTS_DIR.glob(f"*-{kind}-{model_slug(model)}*.jsonl"), key=lambda p: p.stat().st_mtime)
    if existing and not new:
        return existing[-1]
    stem = f"{datetime.now(UTC):%Y-%m-%d}-{kind}-{model_slug(model)}"
    path, run = RESULTS_DIR / f"{stem}.jsonl", 2
    while path.exists():
        path, run = RESULTS_DIR / f"{stem}-run{run}.jsonl", run + 1
    return path


def load_records(path: Path) -> list[ReportRecord]:
    if not path.exists():
        return []
    return [ReportRecord.model_validate_json(line) for line in path.read_text(encoding="utf-8").splitlines()
            if line]


def summarize(records: list[ReportRecord]) -> dict:
    ok = list({r.topic_id: r for r in records if r.status == "ok"}.values())

    def mean(key: str) -> float | None:
        values = [r.scores[key] for r in ok if r.scores.get(key) is not None]
        return round(sum(values) / len(values), 3) if values else None

    def total(key: str) -> int:
        return sum(int(r.scores.get(key) or 0) for r in ok)

    return {"topics": len(ok), "citation_valid_rate": mean("citation_valid_rate"),
            "key_findings_cited_rate": mean("key_findings_cited_rate"),
            "evidence_used_rate": mean("evidence_used_rate"), "cited_recall": mean("cited_recall"),
            "evidence_recall": mean("evidence_recall"), "citations": total("citations"),
            "unresolved": total("unresolved"), "bare_numbers": total("bare_numbers"),
            "uncited_findings": total("uncited_findings"), "sections_missing": total("sections_missing"),
            "writer_references": total("writer_references"), "mean_words": mean("words"),
            "flash_calls": total("attempts"), "input_tokens": total("input_tokens"),
            "output_tokens": total("output_tokens"),
            "canary_leaks": sum(1 for r in ok if r.scores.get("canary_leaked"))}


def format_scores(s: dict) -> str:
    return (f"citations valid {s['citation_valid_rate'] or 0:.2f} · key findings cited "
            f"{s['key_findings_cited_rate'] or 0:.2f} · cited recall {s['cited_recall'] or 0:.2f} "
            f"(ceiling {s['evidence_recall'] or 0:.2f}) · {s['evidence_cited']}/{s['evidence_given']} evidence used · "
            f"{s['words']} words · {s['attempts']} call{'s' if s['attempts'] != 1 else ''}")


async def run(todo: list[tuple[Topic, ResearchRecord]], model: str, path: Path, research_file: str,
              interval: float, writer=None, waits: tuple[float, ...] = OVERLOAD_WAITS,
              first_round: bool = False) -> list[ReportRecord]:
    path.parent.mkdir(parents=True, exist_ok=True)
    markdown_dir = path.with_suffix("")
    writer = writer or chat_model(ROLE, model=model)
    for index, (topic, research) in enumerate(todo):
        if index:
            await asyncio.sleep(interval)
        started, clock = datetime.now(UTC), time.monotonic()
        try:
            report = await write_with_retries(topic, facts_from(topic, research, first_round), model, writer,
                                              waits)
            record = ReportRecord(system="b1" if first_round else "s", topic_id=topic.id, model=model,
                                  research_file=research_file, status="ok",
                                  started_at=started, latency_s=round(time.monotonic() - clock, 1), report=report,
                                  scores=score(topic, report, research))
            markdown_dir.mkdir(parents=True, exist_ok=True)
            (markdown_dir / f"{topic.id}.md").write_text(report.markdown, encoding="utf-8")
            print(f"{topic.id}: ok · {format_scores(record.scores)}")
        except StopRun as stop:
            print(f"\nStopped: {stop} Rerun later; finished topics are kept and skipped.")
            break
        except Exception as error:  # noqa: BLE001 - kept as a result so it can be inspected
            record = ReportRecord(system="b1" if first_round else "s", topic_id=topic.id, model=model,
                                  research_file=research_file, status="error",
                                  started_at=started, latency_s=round(time.monotonic() - clock, 1),
                                  error=f"{type(error).__name__}: {str(error)[:300]}")
            print(f"{topic.id}: error · {record.error}")
        with path.open("a", encoding="utf-8") as file:
            file.write(record.model_dump_json() + "\n")
    return load_records(path)


def rebuild(path: Path, research: dict[str, ResearchRecord]) -> list[ReportRecord]:
    """Re-run the citation check on the saved drafts. `verify` is pure code, so this makes no model call."""
    topics = {t.id: t for t in load_topics()}
    records = []
    for record in load_records(path):
        if record.status == "ok" and record.report and record.topic_id in research:
            topic = topics[record.topic_id]
            facts = facts_from(topic, research[record.topic_id], record.system == "b1")
            report = build_report(record.report.draft, facts)
            record = record.model_copy(update={"report": report, "scores": score(topic, report,
                                                                                 research[record.topic_id])})
            (path.with_suffix("") / f"{topic.id}.md").write_text(report.markdown, encoding="utf-8")
            print(f"{topic.id}: rebuilt · {format_scores(record.scores)}")
        records.append(record)
    path.write_text("".join(r.model_dump_json() + "\n" for r in records), encoding="utf-8")
    return records


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("topics", nargs="*", help="topic ids (default: every topic in the research file)")
    parser.add_argument("--model", default=model_id(ROLE))
    parser.add_argument("--research", type=Path, help="research results file (default: the latest)")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--new", action="store_true", help="start a new results file")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--rebuild", action="store_true", help="re-check saved drafts; no model calls")
    parser.add_argument("--first-round", action="store_true",
                        help="B1: write from the first research round only (same research, no follow-ups)")
    args = parser.parse_args(argv)

    path = results_path(args.model, args.new, args.first_round)
    saved = load_records(path)
    research_file = args.research or (research_eval.RESULTS_DIR / saved[0].research_file if saved   # a resumed
                                      else latest_research())                     # file keeps its research
    if research_file is None or not research_file.exists():
        print("No research results found: run evaluation.research_eval first.")
        return 1
    research = {r.topic_id: r for r in research_eval.load_records(research_file) if r.status == "ok"}
    if args.rebuild:
        summary = summarize(rebuild(path, research))
        path.with_suffix(".summary.json").write_text(json.dumps(summary, indent=2) + "\n")
        print(f"\n{summary['topics']} reports rebuilt, 0 model calls\n{json.dumps(summary, indent=2)}")
        return 0
    done = {r.topic_id for r in saved if r.status == "ok"}
    topics = [t for t in load_topics() if t.id in research and t.id not in done
              and (not args.topics or t.id in args.topics)]
    todo = [(t, research[t.id]) for t in topics][:args.limit]

    print(f"Research from {research_file.name}")
    print(f"{len(todo)} topics · {len(todo)} calls to {args.model} expected, at most {2 * len(todo)} "
          "· 0 Flash-Lite calls · 0 Tavily credits")
    if warning := daily_warning(args.model, len(todo)):
        print(warning)
    if args.dry_run:
        for topic, record in todo:
            facts = facts_from(topic, record, args.first_round)
            chars = sum(len(text) for _, text in writer_messages(facts))
            print(f"  {topic.id}: {len(facts.verified)} verified items · ~{chars // 4:,} input tokens")
        return 0
    print(f"Writing to {path.relative_to(Path(__file__).parent.parent)}")
    records = asyncio.run(run(todo, args.model, path, research_file.name, pace(args.model),
                              first_round=args.first_round))
    flush()
    summary = summarize(records)
    path.with_suffix(".summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(f"\n{summary['topics']} reports written\n{json.dumps(summary, indent=2)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
