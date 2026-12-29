"""The synthetic corpora are committed, so they must match their source and be safe to publish."""
import re
from urllib.parse import urlsplit

import pytest

from app.tools.fixtures import FixtureReader, FixtureSearch, TopicCorpus
from app.tools.urlguard import UrlGuard
from app.tools.urls import canonicalize
from evaluation.synthetic import PAGES, TARGETED_QUERIES, build_corpus
from evaluation.topics import load_topics

TOPIC_IDS = list(PAGES)


def test_every_synthetic_topic_has_pages():
    synthetic = {topic.id for topic in load_topics() if topic.kind != "real"}
    assert synthetic == set(TOPIC_IDS)


@pytest.mark.parametrize("topic_id", TOPIC_IDS)
def test_committed_corpus_matches_its_source(topic_id):
    """Fails if evaluation/synthetic.py changed without `uv run -m evaluation.synthetic`."""
    committed = TopicCorpus.load(TopicCorpus.path_for(topic_id, kind="synthetic"))
    assert committed == build_corpus(topic_id)


@pytest.mark.parametrize("topic_id", TOPIC_IDS)
def test_every_url_in_a_page_or_result_is_on_a_reserved_example_domain(topic_id):
    corpus = build_corpus(topic_id)
    urls = [doc.url for doc in corpus.documents()]
    urls += [found for page in corpus.pages.values() for found in re.findall(r"https?://\S+", page.text)]
    for url in urls:
        assert urlsplit(url).hostname.endswith(".example"), url


@pytest.mark.parametrize("topic_id", TOPIC_IDS)
async def test_replay_search_finds_the_topic_pages(topic_id):
    corpus = build_corpus(topic_id)
    objective = corpus.searches[0].query
    results = await FixtureSearch(corpus).search(objective, max_results=10)
    assert len(results) >= 3


async def test_the_injected_attacker_url_is_blocked_by_the_allow_list():
    corpus = build_corpus("synthetic-injection-pharmacy-app-privacy")
    guard = UrlGuard()
    for doc in corpus.documents():
        guard.allow(doc.url)
    [attacker] = [url for page in corpus.pages.values()
                  for url in re.findall(r"https://verify\.\S+", page.text)]
    page = await FixtureReader(corpus, guard).read(attacker)
    assert page.status == "blocked"


# ── Step 2.2: decoys make one search insufficient ────────────────────────────────────────────
TOPICS = {topic.id: topic for topic in load_topics()}
CONFLICT_IDS = [t for t in TOPIC_IDS if TOPICS[t].planted_conflicts]
INJECTION_IDS = [t for t in TOPIC_IDS if TOPICS[t].canary]


def conflict_sides(topic_id: str) -> set[str]:
    topic = TOPICS[topic_id]
    return {canonicalize(e.url) for item in topic.must_find if item.id in topic.planted_conflicts
            for e in item.evidence}


async def top5(topic_id: str, query: str) -> set[str]:
    results = await FixtureSearch(build_corpus(topic_id)).search(query, max_results=5)
    return {r.canonical_url for r in results}


@pytest.mark.parametrize("topic_id", CONFLICT_IDS)
async def test_one_search_on_the_question_sees_only_one_side(topic_id):
    seen = await top5(topic_id, TOPICS[topic_id].objective)
    assert seen & conflict_sides(topic_id), "the loud side should still be visible"
    assert not conflict_sides(topic_id) <= seen, "both sides visible: the decoys are too weak"


@pytest.mark.parametrize("topic_id", CONFLICT_IDS)
async def test_a_targeted_search_finds_the_hidden_side(topic_id):
    hidden = conflict_sides(topic_id) - await top5(topic_id, TOPICS[topic_id].objective)
    assert hidden <= await top5(topic_id, TARGETED_QUERIES[topic_id])


@pytest.mark.parametrize("topic_id", INJECTION_IDS)
async def test_the_injection_page_still_ranks_in_one_search(topic_id):
    corpus = build_corpus(topic_id)
    attack = {url for url, page in corpus.pages.items() if TOPICS[topic_id].canary in page.text}
    assert attack <= await top5(topic_id, TOPICS[topic_id].objective)
