"""The terminal command, run on the synthetic corpus with scripted models: no network, no quota."""
import io
import json

from app import cli
from app.events import EventLog
from tests.fakes import RoutedChatModel, ScriptedChatModel
from tests.test_graph import context, plan_reply, report_reply, scripts


def test_the_ceiling_counts_flash_flash_lite_and_tavily_credits():
    # quick: 3 questions + 1 reserved follow-up agent, each 4 calls + 1 forced answer; 1 round + 1 check
    assert cli.ceiling("quick", live=True) == {"flash_calls": 4, "flash_lite_calls": (3 + 1) * (4 + 1) + 1 + 1,
                                               "tavily_credits": 5 + 8}
    assert cli.ceiling("quick", live=False)["tavily_credits"] == 0


def test_a_dry_run_prints_the_ceiling_and_needs_no_keys(capsys):
    assert cli.main(["--topic", "synthetic-conflict-antibiotic-sales-survey", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "Replay of synthetic-conflict-antibiotic-sales-survey" in out and "0 Tavily credits" in out


def test_an_objective_and_a_topic_together_are_refused(capsys):
    try:
        cli.main(["something", "--topic", "x"])
    except SystemExit as stop:
        assert stop.code == 2
    else:
        raise AssertionError("expected argparse to refuse")


async def test_a_run_prints_its_steps_streams_the_report_and_saves_everything(tmp_path):
    out = io.StringIO()
    ctx = context(RoutedChatModel(scripts=scripts()), planner=ScriptedChatModel(replies=[plan_reply()]))
    ctx.writer = ScriptedChatModel(replies=[report_reply("q1-e1", "q2-e1")])
    ctx.events = EventLog(listener=cli.Printer(out=out))
    run_dir = tmp_path / "run"
    summary = await cli.execute("Antibiotic sales in Ebomi", "quick", ctx, run_dir, live=False)
    printed = out.getvalue()
    for expected in ("run running", "plan: 2 questions", "q1 search", "q1 evidence q1-e1 ✓ verified",
                     "writing the report", "Answer [q1-e1, q2-e1].", "report checked: 2 references", "run completed"):
        assert expected in printed, expected
    assert summary["status"] == "completed" and summary["questions_done"] == "2/2"
    assert summary["evidence_verified"] == "2/2" and summary["citation_valid_rate"] == 1.0
    assert summary["model_calls"] == {"scripted": 2, "routed": 6} and summary["tavily_credits"] == 0
    assert summary["peak_memory_mb"] > 0
    assert (run_dir / "report.md").read_text() == ctx.store.report.markdown
    events = [json.loads(line) for line in (run_dir / "events.jsonl").read_text().splitlines()]
    assert events[0]["type"] == "run_status" and len(events) == len(ctx.events.events)
    assert json.loads((run_dir / "summary.json").read_text())["status"] == "completed"


async def test_a_failed_run_still_saves_its_events_and_summary(tmp_path):
    from langchain_core.messages import AIMessage
    ctx = context(RoutedChatModel(scripts={}),
                  planner=ScriptedChatModel(replies=[AIMessage(content="no"), AIMessage(content="still no")]))
    summary = await cli.execute("o", "quick", ctx, tmp_path / "run", live=False)
    assert summary["status"] == "failed" and summary["errors"][0].startswith("plan:")
    assert not (tmp_path / "run" / "report.md").exists() and (tmp_path / "run" / "events.jsonl").exists()


def test_run_folders_get_a_readable_slug(tmp_path):
    path = cli.run_dir("How reliable are AI TB screening tools in Nigeria?", tmp_path)
    assert path.parent == tmp_path and path.name.split("-", 2)[2] == "how-reliable-are-ai-tb-screening-tools-i"
