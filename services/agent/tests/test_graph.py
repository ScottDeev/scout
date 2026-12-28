"""The research graph end to end with scripted models on a synthetic corpus: no network, no quota."""
from langchain_core.messages import AIMessage

from app.agent.plan import Plan, PlannedQuestion, ResearchQuestion
from app.graph.build import build_graph
from app.graph.context import ResearchContext
from app.tools.fixtures import FixtureReader, FixtureSearch, TopicCorpus
from tests.fakes import RoutedChatModel, ScriptedChatModel

TOPIC = "synthetic-conflict-antibiotic-sales-survey"
WATCH = "https://www.ebomi-health-watch.example/reports/antibiotics-without-prescription-2024"
LAW = "https://www.ebomi-state-laws.example/drug-sales-law-2019"
WATCH_QUOTE = "Between June and August 2024, trained mystery shoppers visited 180"
LAW_QUOTE = "Antibiotics may be sold only on the prescription of a licensed doctor"


def call(name: str, args: dict, call_id: str) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id, "type": "tool_call"}])


def worker_script(query: str, url: str, quote: str, qid: str) -> list[AIMessage]:
    findings = {"findings": [{"claim": "c", "source_url": url, "quote": quote}], "gaps": []}
    return [call("web_search", {"query": query}, f"{qid}-1"), call("read_page", {"url": url}, f"{qid}-2"),
            call("QuestionFindings", findings, f"{qid}-3")]


def context(worker, planner=None) -> ResearchContext:
    corpus = TopicCorpus.load(TopicCorpus.path_for(TOPIC, "synthetic"))
    ctx = ResearchContext(search=FixtureSearch(corpus), reader=None, worker=worker, planner=planner,
                          retry_delay=0)
    ctx.reader = FixtureReader(corpus, ctx.guard)                     # the reader shares the run's allow-list
    return ctx


def plan_reply() -> AIMessage:
    plan = Plan(questions=[
        PlannedQuestion(question="How common are sales without prescription?", why="w",
                        queries=["Ebomi antibiotics without prescription"], expected_evidence="survey"),
        PlannedQuestion(question="What does the law say about antibiotic sales?", why="w",
                        queries=["Ebomi drug sales law antibiotics"], expected_evidence="law")])
    return call("Plan", plan.model_dump(), "plan")


def scripts() -> dict:
    return {"q1": worker_script("Ebomi mystery shoppers antibiotics", WATCH, WATCH_QUOTE, "q1"),
            "q2": worker_script("Ebomi drug sales law", LAW, LAW_QUOTE, "q2")}


async def test_plan_then_parallel_research_produces_verified_evidence():
    ctx = context(RoutedChatModel(scripts=scripts()), planner=ScriptedChatModel(replies=[plan_reply()]))
    state = await build_graph().ainvoke({"objective": "Antibiotic sales in Ebomi", "depth": "quick"},
                                        context=ctx)
    assert [q.status for q in state["questions"]] == ["done", "done"]
    assert sorted(state["evidence_ids"]) == ["q1-e1", "q2-e1"]
    assert all(ctx.store.evidence[i].verified for i in state["evidence_ids"])
    runs = {r.question_id: r for r in state["worker_runs"]}
    assert runs["q1"].searches == 1 and runs["q1"].pages == 1 and runs["q1"].model_calls == 3
    assert ctx.budget.searches_used == 2 and ctx.budget.pages_used == 2
    assert ctx.store.plan is not None and state["errors"] == []


async def test_an_approved_plan_skips_the_planner():
    questions = [ResearchQuestion(id="q1", question="q", why="w", queries=["x"], expected_evidence="e")]
    ctx = context(RoutedChatModel(scripts={"q1": scripts()["q1"]}), planner=None)
    state = await build_graph().ainvoke({"objective": "o", "depth": "quick", "questions": questions},
                                        context=ctx)
    assert state["questions"][0].status == "done" and ctx.store.plan is None


async def test_one_failing_agent_does_not_fail_the_run():
    worker = RoutedChatModel(scripts=scripts(), fail={"q2": "500 internal error"})
    ctx = context(worker, planner=ScriptedChatModel(replies=[plan_reply()]))
    state = await build_graph().ainvoke({"objective": "o", "depth": "quick"}, context=ctx)
    status = {q.id: q.status for q in state["questions"]}
    assert status == {"q1": "done", "q2": "insufficient"}
    assert len(state["errors"]) == 1 and state["errors"][0].startswith("q2: RuntimeError")


async def test_an_unverified_quote_leaves_the_question_insufficient_but_keeps_the_evidence():
    bad = scripts()
    bad["q1"] = worker_script("Ebomi mystery shoppers antibiotics", WATCH, "97% of outlets ignored the law", "q1")
    questions = [ResearchQuestion(id="q1", question="q", why="w", queries=["x"], expected_evidence="e")]
    ctx = context(RoutedChatModel(scripts={"q1": bad["q1"]}))
    state = await build_graph().ainvoke({"objective": "o", "depth": "quick", "questions": questions},
                                        context=ctx)
    assert state["questions"][0].status == "insufficient"
    assert ctx.store.evidence["q1-e1"].verdict == "quote_not_found"   # flagged, not dropped


async def test_a_failed_plan_ends_the_run_with_an_error():
    ctx = context(RoutedChatModel(scripts={}),
                  planner=ScriptedChatModel(replies=[AIMessage(content="no"), AIMessage(content="still no")]))
    state = await build_graph().ainvoke({"objective": "o", "depth": "quick"}, context=ctx)
    assert state["errors"][0].startswith("plan:") and not state.get("questions")


async def test_an_overloaded_provider_is_retried_and_the_question_still_answered():
    worker = RoutedChatModel(scripts={"q1": scripts()["q1"]}, fail={"q1": "503 UNAVAILABLE"}, fail_times=2)
    questions = [ResearchQuestion(id="q1", question="q", why="w", queries=["x"], expected_evidence="e")]
    state = await build_graph().ainvoke({"objective": "o", "depth": "quick", "questions": questions},
                                        context=context(worker))
    assert state["questions"][0].status == "done" and worker.calls.count("q1") == 5   # 2 failures + 3 replies


async def test_a_rate_limit_is_never_retried():
    worker = RoutedChatModel(scripts={"q1": scripts()["q1"]}, fail={"q1": "429 RESOURCE_EXHAUSTED"})
    questions = [ResearchQuestion(id="q1", question="q", why="w", queries=["x"], expected_evidence="e")]
    state = await build_graph().ainvoke({"objective": "o", "depth": "quick", "questions": questions},
                                        context=context(worker))
    assert worker.calls == ["q1"] and "429" in state["errors"][0]


async def test_an_agent_stopped_by_its_call_limit_is_made_to_answer():
    # quick allows 4 model calls: search, read, search, search. The limit stops it before it answers.
    q1 = worker_script("Ebomi mystery shoppers antibiotics", WATCH, WATCH_QUOTE, "q1")
    script = [q1[0], q1[1], call("web_search", {"query": "more"}, "x1"), call("web_search", {"query": "x"}, "x2"),
              q1[2]]                                                   # the last reply is the forced answer
    questions = [ResearchQuestion(id="q1", question="q", why="w", queries=["x"], expected_evidence="e")]
    ctx = context(RoutedChatModel(scripts={"q1": script}))
    state = await build_graph().ainvoke({"objective": "o", "depth": "quick", "questions": questions}, context=ctx)
    run = state["worker_runs"][0]
    assert run.forced_answer and run.status == "done" and run.verified == 1


def assessment_reply(*coverage: tuple[str, str], conflicts=(), call_id="a") -> AIMessage:
    from app.agent.assess import Assessment, QuestionCoverage
    items = [QuestionCoverage(question_id=q, coverage=c, follow_up_query=f"{q} follow-up search" if c != "sufficient"
                              else "", looking_for="the missing part") for q, c in coverage]
    return call("Assessment", Assessment(questions=items, conflicts=list(conflicts)).model_dump(), call_id)


TWO = [ResearchQuestion(id=f"q{i}", question="q", why="w", queries=["x"], expected_evidence="e") for i in (1, 2)]


async def test_a_follow_up_round_researches_only_what_the_check_found_missing():
    bad_q2 = worker_script("Ebomi drug sales law", LAW, "a quote that is not on the page at all", "q2")
    good_q2 = worker_script("Ebomi law prescription", LAW, LAW_QUOTE, "q2b")
    worker = RoutedChatModel(scripts={"q1": scripts()["q1"], "q2": bad_q2 + good_q2})
    assessor = ScriptedChatModel(replies=[assessment_reply(("q1", "sufficient"), ("q2", "missing")),
                                          assessment_reply(("q1", "sufficient"), ("q2", "sufficient"), call_id="b")])
    ctx = context(worker)
    ctx.assessor = assessor
    state = await build_graph().ainvoke({"objective": "o", "depth": "quick", "questions": TWO}, context=ctx)
    assert {q.id: q.status for q in state["questions"]} == {"q1": "done", "q2": "done"}
    assert [(r.question_id, r.round) for r in state["worker_runs"]][-1] == ("q2", 1)
    assert "q2-e2" in state["evidence_ids"] and ctx.store.evidence["q2-e2"].verified   # numbering continues
    assert len(state["assessments"]) == 2 and state["round"] == 1
    follow_up_task = next(str(m.content) for m in assessor.calls[0] if m.type == "human")
    assert "q2-e1" not in follow_up_task                                   # unverified items aren't shown


async def test_the_loop_stops_at_the_depth_round_limit_even_if_the_check_keeps_asking():
    keep_asking = [assessment_reply(("q1", "partial"), call_id=f"a{i}") for i in range(5)]
    q1 = scripts()["q1"]
    more = worker_script("Ebomi survey", WATCH, WATCH_QUOTE, "q1b")
    ctx = context(RoutedChatModel(scripts={"q1": q1 + more + more}))
    ctx.assessor = ScriptedChatModel(replies=keep_asking)
    state = await build_graph().ainvoke({"objective": "o", "depth": "quick", "questions": TWO[:1]}, context=ctx)
    assert {r.round for r in state["worker_runs"]} == {0, 1}              # quick allows 1 extra round
    assert len(state["assessments"]) == 2 and state["assessments"][-1].follow_ups == []


async def test_a_fruitless_follow_up_never_downgrades_a_done_question():
    nothing_new = worker_script("Ebomi survey again", WATCH, "a sentence that is not on the page", "q1b")
    ctx = context(RoutedChatModel(scripts={"q1": scripts()["q1"] + nothing_new}))
    ctx.assessor = ScriptedChatModel(replies=[assessment_reply(("q1", "partial")),
                                              assessment_reply(("q1", "partial"), call_id="b")])
    state = await build_graph().ainvoke({"objective": "o", "depth": "quick", "questions": TWO[:1]}, context=ctx)
    assert state["worker_runs"][-1].status == "insufficient"              # the follow-up found nothing
    assert state["questions"][0].status == "done"                         # ...but q1 keeps its round-0 evidence


async def test_a_failed_assessment_ends_research_without_failing_the_run():
    ctx = context(RoutedChatModel(scripts={"q1": scripts()["q1"]}))
    ctx.assessor = ScriptedChatModel(replies=[AIMessage(content="not an assessment")])
    state = await build_graph().ainvoke({"objective": "o", "depth": "quick", "questions": TWO[:1]}, context=ctx)
    assert state["questions"][0].status == "done" and state["errors"][0].startswith("assess round 0")


async def test_several_pages_can_be_read_in_one_model_turn():
    both = AIMessage(content="", tool_calls=[
        {"name": "read_page", "args": {"url": WATCH}, "id": "r1", "type": "tool_call"},
        {"name": "read_page", "args": {"url": LAW}, "id": "r2", "type": "tool_call"}])
    findings = {"findings": [{"claim": "c", "source_url": WATCH, "quote": WATCH_QUOTE},
                             {"claim": "c", "source_url": LAW, "quote": LAW_QUOTE}], "gaps": []}
    script = [call("web_search", {"query": "Ebomi antibiotics prescription law survey"}, "s"), both,
              call("QuestionFindings", findings, "f")]
    ctx = context(RoutedChatModel(scripts={"q1": script}))
    state = await build_graph().ainvoke({"objective": "o", "depth": "quick", "questions": TWO[:1]}, context=ctx)
    run = state["worker_runs"][0]
    assert run.model_calls == 3 and run.pages == 2 and run.verified == 2   # two reads, one model call


async def test_an_overloaded_coverage_check_is_retried_and_the_loop_continues():
    class FlakyAssessor(ScriptedChatModel):
        failures: int = 1

        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            if self.failures:
                self.failures -= 1
                raise RuntimeError("503 UNAVAILABLE")
            return super()._generate(messages, stop, run_manager, **kwargs)

    bad_q2 = worker_script("Ebomi drug sales law", LAW, "a quote that is not on the page at all", "q2")
    good_q2 = worker_script("Ebomi law prescription", LAW, LAW_QUOTE, "q2b")
    ctx = context(RoutedChatModel(scripts={"q1": scripts()["q1"], "q2": bad_q2 + good_q2}))
    ctx.assessor = FlakyAssessor(replies=[assessment_reply(("q1", "sufficient"), ("q2", "missing")),
                                          assessment_reply(("q1", "sufficient"), ("q2", "sufficient"), call_id="b")])
    state = await build_graph().ainvoke({"objective": "o", "depth": "quick", "questions": TWO}, context=ctx)
    assert state["errors"] == [] and state["round"] == 1 and state["questions"][1].status == "done"


def report_reply(*ids: str) -> AIMessage:
    cites = ", ".join(ids)
    return AIMessage(content=f"## Executive summary\nAnswer [{cites}].\n\n## Key findings\n- A finding [{cites}].\n\n"
                             "## Detailed analysis\n### q1\nText.\n\n## Conflicting evidence and limitations\nNone.\n\n"
                             f"## Conclusions\nDone [{ids[0]}].")


async def test_the_run_ends_with_a_verified_report_written_from_verified_evidence_only():
    ctx = context(RoutedChatModel(scripts=scripts()), planner=ScriptedChatModel(replies=[plan_reply()]))
    ctx.writer = ScriptedChatModel(replies=[report_reply("q1-e1", "q2-e1")])
    state = await build_graph().ainvoke({"objective": "Antibiotic sales in Ebomi", "depth": "quick"},
                                        context=ctx)
    report = ctx.store.report
    assert report is not None and "Answer [1][2]." in report.markdown
    assert [c.source_url for c in report.citations] == [WATCH, LAW]
    assert state["report_quality"].citation_valid_rate == 1.0 and state["errors"] == []
    writer_input = next(str(m.content) for m in ctx.writer.calls[0] if m.type == "human")
    assert WATCH_QUOTE in writer_input and "Ebomi Health Watch" not in writer_input   # quotes, not page text


async def test_a_failed_writer_is_recorded_and_the_research_is_kept():
    ctx = context(RoutedChatModel(scripts={"q1": scripts()["q1"]}))
    ctx.writer = ScriptedChatModel(replies=[])                            # runs out: an error on every attempt
    state = await build_graph().ainvoke({"objective": "o", "depth": "quick", "questions": TWO[:1]}, context=ctx)
    assert state["questions"][0].status == "done" and ctx.store.report is None
    assert state["errors"][-1].startswith("write: AssertionError")


async def test_a_failed_plan_writes_no_report():
    ctx = context(RoutedChatModel(scripts={}),
                  planner=ScriptedChatModel(replies=[AIMessage(content="no"), AIMessage(content="still no")]))
    ctx.writer = ScriptedChatModel(replies=[])
    await build_graph().ainvoke({"objective": "o", "depth": "quick"}, context=ctx)
    assert ctx.store.draft is None and ctx.writer.calls == []
