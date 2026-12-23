from types import SimpleNamespace

from app.tools.fixtures import TopicCorpus
from evaluation.baselines import SYSTEM_PROMPT, build_messages, gather_sources, run_b0
from evaluation.reports import Citation, CitedReport, Finding, render_markdown
from evaluation.topics import load_topics

TOPIC_ID = "synthetic-conflict-antibiotic-sales-survey"


def topic_and_corpus(topic_id: str = TOPIC_ID):
    topic = next(t for t in load_topics() if t.id == topic_id)
    return topic, TopicCorpus.load(TopicCorpus.path_for(topic_id, "synthetic"))


class FakeWriter:
    """Stands in for a structured-output chat model; records what it was sent."""
    def __init__(self, parsed, usage=None):
        self.parsed, self.usage, self.sent = parsed, usage or {}, []

    async def ainvoke(self, messages, config=None):
        self.sent.append(messages)
        self.config = config
        return {"raw": SimpleNamespace(usage_metadata=self.usage), "parsed": self.parsed, "parsing_error": None}


async def test_sources_are_the_top_search_results_read_through_the_allow_list():
    topic, corpus = topic_and_corpus()
    sources = await gather_sources(corpus, topic.objective)
    assert 1 <= len(sources) <= 5 and all(page.status == "ok" for page in sources)


async def test_the_prompt_numbers_sources_and_marks_them_untrusted():
    topic, corpus = topic_and_corpus()
    sources = await gather_sources(corpus, topic.objective)
    [(_, system), (_, user)] = build_messages(topic.objective, sources)
    assert "untrusted" in system and system == SYSTEM_PROMPT
    assert user.startswith(f"Research objective: {topic.objective}") and "[1] " in user


async def test_run_b0_records_usage_sources_and_scores():
    topic, corpus = topic_and_corpus()
    report = CitedReport(summary="s", findings=[Finding(statement="f", citations=[
        Citation(source=1, quote="definitely not in any page at all, made up")])], conflicts=[], limitations=[])
    writer = FakeWriter(report, {"input_tokens": 900, "output_tokens": 200, "total_tokens": 1100})
    record = await run_b0(topic, corpus, writer, "fake:model")
    assert record.status == "ok" and record.usage["input_tokens"] == 900
    assert len(record.sources) >= 1 and record.scores["quote_verified_rate"] == 0.0
    assert len(writer.sent) == 1


async def test_unparseable_output_is_an_error_record_not_a_crash():
    topic, corpus = topic_and_corpus()
    record = await run_b0(topic, corpus, FakeWriter(None), "fake:model")
    assert record.status == "error" and "unparseable" in record.error


def test_render_markdown_lists_findings_conflicts_and_numbered_sources():
    report = CitedReport(summary="Short answer.", findings=[Finding(statement="A", citations=[
        Citation(source=1, quote="q")])], conflicts=["82% vs 14%"], limitations=["none"])
    text = render_markdown(report, ["https://a.example/1"])
    assert "Short answer." in text and '[1] "q"' in text and "82% vs 14%" in text and "[1] https://a.example/1" in text
