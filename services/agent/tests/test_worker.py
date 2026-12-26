"""The question worker's loop, run with a scripted model on a synthetic corpus: no network."""
import pytest
from langchain_core.messages import AIMessage, ToolMessage

from app.agent.tools import UNTRUSTED_NOTE, ResearchLog, research_tools
from app.agent.worker import QuestionFindings, build_question_agent
from app.tools.fixtures import FixtureReader, FixtureSearch, TopicCorpus
from app.tools.urlguard import UrlGuard
from tests.fakes import ScriptedChatModel

TOPIC = "synthetic-conflict-antibiotic-sales-survey"
WATCH = "https://www.ebomi-health-watch.example/reports/antibiotics-without-prescription-2024"
QUOTE = "82% of the outlets visited sold antibiotics without a prescription."


def setup():
    corpus = TopicCorpus.load(TopicCorpus.path_for(TOPIC, "synthetic"))
    guard, log = UrlGuard(), ResearchLog()
    return research_tools(FixtureSearch(corpus), FixtureReader(corpus, guard), guard, log), log


def call(name: str, args: dict, call_id: str) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id, "type": "tool_call"}])


def answer(call_id: str = "final") -> AIMessage:
    findings = {"findings": [{"claim": "Most outlets sold antibiotics without prescription.",
                              "source_url": WATCH, "quote": QUOTE}], "gaps": []}
    return call("QuestionFindings", findings, call_id)


async def test_the_worker_searches_reads_and_returns_structured_findings():
    tools, log = setup()
    model = ScriptedChatModel(replies=[
        call("web_search", {"query": "Ebomi antibiotics without prescription survey"}, "1"),
        call("read_page", {"url": WATCH}, "2"),
        answer(),
    ])
    result = await build_question_agent(model, tools, strategy="tool").ainvoke({"messages": [("human", "q")]})
    findings = result["structured_response"]
    assert isinstance(findings, QuestionFindings) and findings.findings[0].quote == QUOTE
    assert log.page(WATCH) is not None and QUOTE in log.page(WATCH).text
    read = next(m for m in result["messages"] if isinstance(m, ToolMessage) and m.name == "read_page")
    assert UNTRUSTED_NOTE in read.content


async def test_a_url_not_returned_by_search_cannot_be_read():
    tools, log = setup()
    model = ScriptedChatModel(replies=[call("read_page", {"url": WATCH}, "1"), answer()])
    result = await build_question_agent(model, tools).ainvoke({"messages": [("human", "q")]})
    read = next(m for m in result["messages"] if isinstance(m, ToolMessage) and m.name == "read_page")
    assert "blocked" in read.content and log.pages == {}


async def test_the_model_call_limit_ends_the_run_in_code():
    tools, _ = setup()
    replies = [call("web_search", {"query": f"query {n}"}, str(n)) for n in range(10)]
    model = ScriptedChatModel(replies=replies)
    result = await build_question_agent(model, tools, max_model_calls=3).ainvoke({"messages": [("human", "q")]})
    assert len(model.calls) == 3 and result.get("structured_response") is None


@pytest.mark.parametrize("strategy", ["provider", "tool"])
def test_both_structured_output_strategies_build(strategy):
    tools, _ = setup()
    assert build_question_agent(ScriptedChatModel(replies=[]), tools, strategy=strategy) is not None
