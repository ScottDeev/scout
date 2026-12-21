from datetime import UTC, datetime

from app.models.sources import PageResult, SearchResult
from app.tools.fixtures import FixtureReader, FixtureSearch, RecordedSearch, TopicCorpus
from app.tools.urlguard import UrlGuard
from app.tools.urls import canonicalize, domain_of

NOW = datetime(2026, 12, 21, tzinfo=UTC)


def result(url: str, title: str, snippet: str = "", rank: int = 1) -> SearchResult:
    return SearchResult(title=title, url=url, canonical_url=canonicalize(url), domain=domain_of(url),
                        snippet=snippet, rank=rank)


def page(url: str, text: str, status: str = "ok") -> PageResult:
    return PageResult(url=url, status=status, text=text, char_count=len(text), retrieved_at=NOW)


def corpus() -> TopicCorpus:
    efavirenz = result("https://a.example/efavirenz", "CYP2B6 and efavirenz levels in Nigerians")
    malaria = result("https://b.example/malaria", "Artemisinin resistance markers", "kelch13 surveillance")
    duplicate = result("https://a.example/efavirenz/?utm_source=x", "CYP2B6 and efavirenz levels in Nigerians")
    return TopicCorpus(
        topic_id="t",
        recorded_at=NOW,
        searches=[RecordedSearch(query="efavirenz", results=[efavirenz, malaria]),
                  RecordedSearch(query="cyp2b6", results=[duplicate])],
        pages={efavirenz.canonical_url: page(efavirenz.url, "Slow metabolisers have higher plasma levels."),
               malaria.canonical_url: page(malaria.url, "", status="failed")},
    )


async def test_search_ranks_by_overlap_and_dedupes():
    found = await FixtureSearch(corpus()).search("efavirenz plasma levels")
    assert [r.url for r in found] == ["https://a.example/efavirenz"]
    assert found[0].rank == 1


async def test_search_with_no_overlap_returns_nothing():
    assert await FixtureSearch(corpus()).search("diabetic retinopathy") == []


async def test_search_is_deterministic():
    search = FixtureSearch(corpus())
    assert await search.search("efavirenz kelch13") == await search.search("efavirenz kelch13")


async def test_reader_returns_recorded_page_and_respects_guard():
    guard = UrlGuard()
    reader = FixtureReader(corpus(), guard)
    assert (await reader.read("https://a.example/efavirenz")).status == "blocked"
    guard.allow("https://a.example/efavirenz")
    assert "plasma" in (await reader.read("https://a.example/efavirenz/")).text
    assert (await FixtureReader(corpus()).read("https://c.example/")).reason == "not in the recorded corpus"


def test_corpus_round_trips(tmp_path):
    path = tmp_path / "t.json"
    corpus().save(path)
    assert TopicCorpus.load(path) == corpus()
