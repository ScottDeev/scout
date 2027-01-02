"""Saving a run to Postgres and resuming it after a crash (TECH_SPEC §7-8), with scripted models: no network.

Needs TEST_DATABASE_URL, like tests/test_db.py.
"""
from sqlalchemy import func, select, text

from app.db.checkpoints import open_checkpointer, serializer
from app.db.models import ConflictRow, EvidenceRow, Question, ReportRow, Run, RunEventRow, Source, SourceText
from app.db.session import make_sessions, transaction
from app.graph.run import run_research
from app.repositories.runs import create_run
from app.runner.persist import RunPersister
from tests.fakes import RoutedChatModel, ScriptedChatModel
from tests.test_db import URL, engine, needs_db  # noqa: F401  (engine is a fixture)
from tests.test_graph import LAW, WATCH, context, plan_reply, report_reply, scripts

OBJECTIVE = "Antibiotic sales in Ebomi"


class Crash(Exception):
    """Stands in for the process dying: raised at the start of a chosen node."""


class CrashingPersister(RunPersister):
    def __init__(self, *args, crash_at: str, **kwargs):
        super().__init__(*args, **kwargs)
        self.crash_at = crash_at

    async def node_started(self, ctx, node):
        if node == self.crash_at:
            raise Crash(node)
        await super().node_started(ctx, node)

    async def finish(self, ctx, status, error=None):
        pass                                   # a dead process never gets to record how it ended


async def new_run(sessions) -> str:
    async with transaction(sessions) as s:
        return (await create_run(s, "user_1", OBJECTIVE, "quick")).id


def full_context():
    ctx = context(RoutedChatModel(scripts=scripts()), planner=ScriptedChatModel(replies=[plan_reply()]))
    ctx.writer = ScriptedChatModel(replies=[report_reply("q1-e1", "q2-e1")])
    return ctx


async def count(s, model, run_id) -> int:
    return await s.scalar(select(func.count()).select_from(model).where(model.run_id == run_id))


@needs_db
async def test_a_full_run_is_saved_as_it_goes(engine):  # noqa: F811
    sessions = make_sessions(engine)
    run_id = await new_run(sessions)
    ctx = full_context()
    ctx.persist = RunPersister(sessions, run_id)
    async with open_checkpointer(URL) as saver:
        await run_research(OBJECTIVE, "quick", ctx, run_id=str(run_id), checkpointer=saver)

    async with sessions() as s:
        run = await s.get(Run, run_id)
        assert (run.status, run.stage) == ("completed", None) and run.finished_at is not None
        assert run.plan["raw"]["questions"][0]["question"].startswith("How common")
        questions = (await s.scalars(select(Question).where(Question.run_id == run_id)
                                     .order_by(Question.position))).all()
        assert [(q.id, q.status) for q in questions] == [("q1", "done"), ("q2", "done")]
        evidence = (await s.scalars(select(EvidenceRow).where(EvidenceRow.run_id == run_id))).all()
        assert sorted(e.id for e in evidence) == ["q1-e1", "q2-e1"] and {e.verdict for e in evidence} == {"verified"}
        sources = (await s.scalars(select(Source).where(Source.run_id == run_id))).all()
        assert {src.url for src in sources} == {WATCH, LAW} and {src.question_id for src in sources} == {"q1", "q2"}
        texts = await s.scalar(select(func.count()).select_from(SourceText)
                               .where(SourceText.source_id.in_([src.id for src in sources])))
        assert texts == 2
        report = await s.get(ReportRow, run_id)
        assert "Answer [1][2]." in report.markdown and len(report.citations) == 2
        assert report.draft["written_by"] == "model" and report.quality["citation_valid_rate"] == 1.0
        seqs = list(await s.scalars(select(RunEventRow.seq).where(RunEventRow.run_id == run_id)
                                    .order_by(RunEventRow.seq)))
        assert seqs == list(range(1, len(ctx.events.events) + 1))        # every event, none missing
        payloads = " ".join(str(p) for p in await s.scalars(select(RunEventRow.payload)
                                                            .where(RunEventRow.run_id == run_id)))
        page = ctx.log.page(WATCH).text
        assert page[300:380] not in payloads                              # events stay small: never page text
        checkpoints = await s.scalar(text("SELECT count(*) FROM checkpoints WHERE thread_id = :t"),
                                     {"t": str(run_id)})
        assert checkpoints > 0


@needs_db
async def test_a_run_resumes_from_its_last_finished_step_after_a_crash(engine):  # noqa: F811
    sessions = make_sessions(engine)
    run_id = await new_run(sessions)

    first = full_context()
    first.persist = CrashingPersister(sessions, run_id, crash_at="write")
    async with open_checkpointer(URL) as saver:
        try:
            await run_research(OBJECTIVE, "quick", first, run_id=str(run_id), checkpointer=saver)
            raise AssertionError("the crash didn't happen")
        except Crash:
            pass
    async with sessions() as s:
        assert (await s.get(Run, run_id)).status == "assessing"           # where it died
        last_seq_before = await s.scalar(select(func.max(RunEventRow.seq)).where(RunEventRow.run_id == run_id))

    # A new process: empty memory. Planner and agents would fail if called: the finished steps must not rerun.
    second = context(RoutedChatModel(scripts={}), planner=ScriptedChatModel(replies=[]))
    second.writer = ScriptedChatModel(replies=[report_reply("q1-e1", "q2-e1")])
    second.persist = RunPersister(sessions, run_id)
    await second.persist.load(second)
    assert sorted(second.store.evidence) == ["q1-e1", "q2-e1"] and second.store.plan is not None
    assert (second.budget.searches_used, second.budget.pages_used) == (2, 2)   # the budget isn't spent twice
    async with open_checkpointer(URL) as saver:
        await run_research(OBJECTIVE, "quick", second, run_id=str(run_id), checkpointer=saver, resume=True)

    assert second.worker.calls == [] and second.planner.calls == []
    assert "Answer [1][2]." in second.store.report.markdown               # written from the reloaded evidence
    assert min(e.seq for e in second.events.events) == last_seq_before + 1
    async with sessions() as s:
        assert (await s.get(Run, run_id)).status == "completed"
        assert await count(s, EvidenceRow, run_id) == 2                    # nothing duplicated
        assert await count(s, Question, run_id) == 2
        assert (await s.get(ReportRow, run_id)).markdown is not None


@needs_db
async def test_saving_the_same_step_twice_never_duplicates_rows(engine):  # noqa: F811
    sessions = make_sessions(engine)
    run_id = await new_run(sessions)
    ctx = full_context()
    ctx.persist = RunPersister(sessions, run_id)
    await run_research(OBJECTIVE, "quick", ctx, run_id=str(run_id))

    again = RunPersister(sessions, run_id)                              # forgets what it saved: writes it all again
    update = {"questions": ctx.store.plan.questions, "conflicts": []}
    await again.node_finished(ctx, "plan", update)
    async with sessions() as s:
        for model, expected in ((Question, 2), (EvidenceRow, 2), (Source, 2), (RunEventRow, len(ctx.events.events)),
                                (ConflictRow, 0)):
            assert await count(s, model, run_id) == expected, model.__tablename__


def test_checkpoints_rebuild_only_scouts_own_types():
    from pydantic import BaseModel

    from app.agent.plan import ResearchQuestion

    class Stranger(BaseModel):
        x: int = 1

    serde = serializer()
    question = ResearchQuestion(id="q1", question="q", why="w", queries=["x"], expected_evidence="e")
    assert serde.loads_typed(serde.dumps_typed({"q": question}))["q"] == question
    loaded = serde.loads_typed(serde.dumps_typed({"s": Stranger()}))["s"]
    assert not isinstance(loaded, Stranger)                             # left as data, its class never called
