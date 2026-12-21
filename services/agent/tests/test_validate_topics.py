from datetime import UTC, datetime

import pytest

from app.models.sources import PageResult
from app.tools.fixtures import TopicCorpus
from app.tools.reader import ok_page
from app.tools.urls import canonicalize
from evaluation.topics import Topic, load_topics
from evaluation.validate_topics import check_topic, normalize

URL = "https://example.org/study"


def corpus_with(*pages: PageResult) -> TopicCorpus:
    return TopicCorpus(topic_id="t", recorded_at=datetime.now(UTC), searches=[],
                       pages={canonicalize(page.url): page for page in pages})


def topic_with(*evidence: dict) -> Topic:
    return Topic.model_validate({
        "id": "t", "kind": "real", "depth": "quick", "objective": "o",
        "must_find": [{"id": "c-1", "type": "fact", "claim": "c", "evidence": list(evidence)}],
    })


def test_normalize_ignores_whitespace_and_soft_hyphens():
    assert normalize("treat\u00ad ment  guide-\nlines") == normalize("treatment guide- lines")


def test_a_quote_present_in_the_page_passes():
    corpus = corpus_with(ok_page(URL, "Intro. The allele was found in 36.4% of people.\nEnd.", max_chars=1000))
    assert check_topic(topic_with({"url": URL, "quote": "found in 36.4%\n of people."}), corpus) == []


def test_a_url_differing_only_in_tracking_params_still_matches():
    corpus = corpus_with(ok_page(URL, "Exact words here.", max_chars=1000))
    assert check_topic(topic_with({"url": URL + "?utm_source=x", "quote": "Exact words"}), corpus) == []


@pytest.mark.parametrize("quote", ["found in 40% of people", "words that are nowhere"])
def test_a_quote_missing_from_the_page_fails(quote):
    corpus = corpus_with(ok_page(URL, "The allele was found in 36.4% of people.", max_chars=1000))
    [problem] = check_topic(topic_with({"url": URL, "quote": quote}), corpus)
    assert "quote not found" in problem


def test_an_unrecorded_or_unreadable_page_fails():
    failed = PageResult(url=URL, status="failed", reason="HTTP 403",
                        retrieved_at=datetime.now(UTC))
    problems = check_topic(topic_with({"url": URL, "quote": "x"}, {"url": "https://other.org", "quote": "x"}),
                           corpus_with(failed))
    assert any("not readable (HTTP 403)" in p for p in problems)
    assert any("not in the corpus" in p for p in problems)


def test_a_claim_without_evidence_fails():
    assert check_topic(topic_with(), corpus_with()) == ["c-1: no evidence"]


def test_recorded_corpora_back_every_must_find_quote():
    """Runs only where the git-ignored corpora exist (a developer machine, not CI)."""
    checked = 0
    for topic in load_topics():
        path = TopicCorpus.path_for(topic.id)
        if topic.must_find and path.exists():
            assert check_topic(topic, TopicCorpus.load(path)) == [], topic.id
            checked += 1
    if not checked:
        pytest.skip("no recorded corpora with must_find claims on this machine")
