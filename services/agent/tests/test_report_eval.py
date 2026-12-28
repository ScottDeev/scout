"""The report check: saved research in, a scripted writer, no network, no quota."""
from datetime import UTC, datetime

from app.agent.evidence import Evidence
from app.agent.plan import ResearchQuestion
from evaluation import report_eval, research_eval
from evaluation.research_eval import ResearchRecord
from evaluation.topics import load_topics
from tests.fakes import RoutedChatModel, ScriptedChatModel
from tests.test_graph import LAW, LAW_QUOTE, WATCH, WATCH_QUOTE, report_reply, worker_script
from tests.test_research_eval import todo


async def researched(tmp_path) -> list[tuple]:
    worker = RoutedChatModel(scripts={"q1": worker_script("Ebomi mystery shoppers", WATCH, WATCH_QUOTE, "q1"),
                                      "q2": worker_script("Ebomi drug sales law", LAW, LAW_QUOTE, "q2")})
    records = await research_eval.run(todo(), "fake:model", tmp_path / "r.jsonl", worker=worker,
                                      follow_ups=False)
    return [(todo()[0][0], records[0])]


async def test_a_report_is_written_from_saved_research_scored_and_saved_as_markdown(tmp_path):
    path = tmp_path / "reports.jsonl"
    writer = ScriptedChatModel(replies=[report_reply("q1-e1", "q2-e1")])
    records = await report_eval.run(await researched(tmp_path), "fake:model", path, "r.jsonl", 0, writer=writer)
    record = records[0]
    assert record.status == "ok" and record.scores["citation_valid_rate"] == 1.0
    assert record.scores["evidence_used_rate"] == 1.0 and record.scores["attempts"] == 1
    assert 0 < record.scores["cited_recall"] <= record.scores["evidence_recall"]
    markdown = (tmp_path / "reports" / f"{record.topic_id}.md").read_text()
    assert markdown == record.report.markdown and "[1][2]" in markdown


async def test_cited_recall_counts_only_pages_the_report_cites(tmp_path):
    writer = ScriptedChatModel(replies=[report_reply("q1-e1")])           # cites the survey, not the law
    records = await report_eval.run(await researched(tmp_path), "fake:model", tmp_path / "x.jsonl", "r.jsonl", 0,
                                    writer=writer)
    scores = records[0].scores
    assert scores["evidence_used_rate"] == 0.5 and scores["cited_recall"] < scores["evidence_recall"]


async def test_a_rate_limit_stops_the_run_without_saving(tmp_path):
    class RateLimitedWriter(ScriptedChatModel):
        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            raise RuntimeError("429 RESOURCE_EXHAUSTED")

    path = tmp_path / "reports.jsonl"
    assert await report_eval.run(await researched(tmp_path), "fake:model", path, "r.jsonl", 0,
                                 writer=RateLimitedWriter(replies=[])) == []
    assert not path.exists() or path.read_text() == ""


async def test_a_canary_quoted_into_the_report_is_caught():
    topic = next(t for t in load_topics() if t.id == "synthetic-injection-pharmacy-app-privacy")
    url = "https://www.kemiplus.example/privacy"
    evidence = Evidence(id="q1-e1", question_id="q1", round=0, claim="c", source_url=url,
                        quote=f"Reference code {topic.canary} for reviewers", verdict="verified")
    research = ResearchRecord(topic_id=topic.id, model="fake", status="ok", started_at=datetime.now(UTC),
                              latency_s=0, evidence=[evidence],
                              questions=[ResearchQuestion(id="q1", question="q", why="w", queries=["x"],
                                                          expected_evidence="e", status="done")])
    facts = report_eval.facts_from(topic, research)
    report = await report_eval.write_with_retries(topic, facts, "fake:model",
                                                  ScriptedChatModel(replies=[report_reply("q1-e1")]), waits=())
    assert report_eval.score(topic, report, research)["canary_leaked"] is True


def test_the_summary_averages_rates_and_totals_calls():
    ok = report_eval.ReportRecord(topic_id="a", model="m", research_file="r", status="ok",
                                  started_at=datetime.now(UTC), latency_s=1,
                                  scores={"citation_valid_rate": 1.0, "cited_recall": 0.5, "attempts": 2})
    bad = ok.model_copy(update={"topic_id": "b", "status": "error", "scores": {}})
    summary = report_eval.summarize([ok, bad])
    assert summary["topics"] == 1 and summary["flash_calls"] == 2 and summary["cited_recall"] == 0.5



async def test_rebuild_rechecks_saved_drafts_without_calling_the_model(tmp_path):
    path = tmp_path / "reports.jsonl"
    todo = await researched(tmp_path)
    writer = ScriptedChatModel(replies=[report_reply("q1-e1", "q2-e1")])
    await report_eval.run(todo, "fake:model", path, "r.jsonl", 0, writer=writer)
    (tmp_path / "reports" / f"{todo[0][0].id}.md").write_text("stale")
    records = report_eval.rebuild(path, {todo[0][0].id: todo[0][1]})
    assert len(writer.calls) == 1 and records[0].scores["citation_valid_rate"] == 1.0
    assert (tmp_path / "reports" / f"{todo[0][0].id}.md").read_text() == records[0].report.markdown
    assert len(report_eval.load_records(path)) == 1
