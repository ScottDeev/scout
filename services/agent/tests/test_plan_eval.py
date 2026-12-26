"""The plan eval runner, with a scripted planner on a synthetic corpus: no network, no quota."""
from langchain_core.messages import AIMessage

from app.agent.plan import Plan, PlannedQuestion
from app.tools.fixtures import TopicCorpus
from evaluation import plan_eval
from evaluation.topics import load_topics
from tests.fakes import ScriptedChatModel

TOPIC = "synthetic-conflict-antibiotic-sales-survey"


def topic():
    return next(t for t in load_topics() if t.id == TOPIC)


def reply(queries: list[str]) -> AIMessage:
    plan = Plan(questions=[PlannedQuestion(question="How common are antibiotic sales without prescription?",
                                           why="w", queries=queries, expected_evidence="survey")])
    return AIMessage(content="", tool_calls=[{"name": "Plan", "args": plan.model_dump(), "id": "p",
                                              "type": "tool_call"}])


class Refusing:
    """A planner whose every call fails with the given provider error."""
    def __init__(self, message: str):
        self.message, self.calls = message, 0

    def with_structured_output(self, *args, **kwargs):
        return self

    async def ainvoke(self, *args, **kwargs):
        self.calls += 1
        raise RuntimeError(self.message)


async def test_query_recall_counts_claims_whose_evidence_page_is_found():
    t = topic()
    corpus = TopicCorpus.load(TopicCorpus.path_for(TOPIC, "synthetic"))
    assert await plan_eval.query_recall(t, corpus, []) == 0.0
    assert await plan_eval.query_recall(t, corpus, ["Ebomi antibiotics prescription survey"]) > 0.0


async def test_a_run_records_the_plan_and_its_scores_then_resumes(tmp_path):
    path = tmp_path / "plans.jsonl"
    planner = ScriptedChatModel(replies=[reply(["Ebomi antibiotics without prescription"])])
    records = await plan_eval.run([topic()], "fake:model", path, interval=0, planner=planner)
    assert records[0].status == "ok" and records[0].plan.questions[0].id == "q1"
    assert set(records[0].scores) >= {"objective_recall", "seed_recall", "plan_recall", "questions"}
    again = await plan_eval.run([topic()], "fake:model", path, interval=0, planner=ScriptedChatModel(replies=[]))
    assert len(again) == 1                                # finished topics are skipped, not re-planned


async def test_a_rate_limit_stops_without_saving_or_retrying(tmp_path):
    path, planner = tmp_path / "plans.jsonl", Refusing("429 RESOURCE_EXHAUSTED")
    assert await plan_eval.run([topic()], "fake:model", path, interval=0, planner=planner) == []
    assert planner.calls == 1


async def test_overload_is_retried_then_stops_with_nothing_saved(tmp_path):
    path, planner = tmp_path / "plans.jsonl", Refusing("503 UNAVAILABLE high demand")
    assert await plan_eval.run([topic()], "fake:model", path, interval=0, planner=planner, waits=(0, 0)) == []
    assert planner.calls == 3                             # the first try and two retries
