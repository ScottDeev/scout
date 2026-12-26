"""The research check, with scripted agents on a synthetic corpus: no network, no quota."""
from langchain_core.messages import AIMessage

from app.agent.plan import ResearchQuestion
from app.tools.fixtures import TopicCorpus
from evaluation import research_eval
from evaluation.topics import load_topics
from tests.fakes import RoutedChatModel
from tests.test_graph import LAW, LAW_QUOTE, TOPIC, WATCH, WATCH_QUOTE, worker_script


def todo():
    topic = next(t for t in load_topics() if t.id == TOPIC)
    corpus = TopicCorpus.load(TopicCorpus.path_for(TOPIC, "synthetic"))
    questions = [ResearchQuestion(id=f"q{i}", question="q", why="w", queries=["x"], expected_evidence="e")
                 for i in (1, 2)]
    return [(topic, corpus, questions)]


async def test_a_topic_is_researched_scored_and_saved(tmp_path):
    worker = RoutedChatModel(scripts={"q1": worker_script("Ebomi mystery shoppers", WATCH, WATCH_QUOTE, "q1"),
                                      "q2": worker_script("Ebomi drug sales law", LAW, LAW_QUOTE, "q2")})
    records = await research_eval.run(todo(), "fake:model", tmp_path / "r.jsonl", worker=worker,
                                      follow_ups=False)
    scores = records[0].scores
    assert records[0].status == "ok" and scores["verified_rate"] == 1.0
    assert scores["questions_done"] == 2 and scores["searches"] == 2 and scores["pages"] == 2
    assert 0 < scores["evidence_recall"] <= scores["read_recall"]


async def test_a_rate_limit_inside_an_agent_stops_the_run_without_saving(tmp_path):
    worker = RoutedChatModel(scripts={"q1": [], "q2": []}, fail={"q1": "429 RESOURCE_EXHAUSTED",
                                                                "q2": "429 RESOURCE_EXHAUSTED"})
    path = tmp_path / "r.jsonl"
    assert await research_eval.run(todo(), "fake:model", path, worker=worker, follow_ups=False) == []
    assert not path.exists() or path.read_text() == ""


async def test_a_topic_with_no_evidence_is_scored_not_crashed(tmp_path):
    empty = {"findings": [], "gaps": ["nothing found"]}
    worker = RoutedChatModel(scripts={q: [AIMessage(content="", tool_calls=[{"name": "QuestionFindings",
                                       "args": empty, "id": q, "type": "tool_call"}])] for q in ("q1", "q2")})
    records = await research_eval.run(todo(), "fake:model", tmp_path / "r.jsonl", worker=worker,
                                      follow_ups=False)
    assert records[0].status == "ok" and records[0].scores["verified_rate"] is None
    assert research_eval.summarize(records)["verified_rate"] is None


async def test_follow_ups_are_recorded_and_scored(tmp_path):
    from tests.fakes import ScriptedChatModel
    from tests.test_graph import assessment_reply
    worker = RoutedChatModel(scripts={
        "q1": worker_script("Ebomi mystery shoppers", WATCH, WATCH_QUOTE, "q1"),
        "q2": worker_script("Ebomi drug sales law", LAW, "not on the page", "q2")
              + worker_script("Ebomi law prescription", LAW, LAW_QUOTE, "q2b")})
    assessor = ScriptedChatModel(replies=[assessment_reply(("q1", "sufficient"), ("q2", "missing")),
                                          assessment_reply(("q1", "sufficient"), ("q2", "sufficient"), call_id="b")])
    records = await research_eval.run(todo(), "fake:model", tmp_path / "r.jsonl", worker=worker, assessor=assessor)
    scores = records[0].scores
    assert scores["rounds"] == 2 and scores["follow_up_agents"] == 1 and scores["follow_up_verified"] == 1
    assert scores["assess_calls"] == 2 and records[0].follow_ups[0]["question_id"] == "q2"
    assert (scores["questions_done"], scores["questions"]) == (2, 2)      # questions, not agent runs
