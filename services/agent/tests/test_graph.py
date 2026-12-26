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
