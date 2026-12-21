from datetime import UTC, datetime

import pytest

from app.models.sources import PageResult
from app.tools.fallback import FallbackReader, TavilyExtractReader, should_fall_back

NOW = datetime(2026, 12, 21, tzinfo=UTC)


def failed(reason: str, status: str = "failed") -> PageResult:
    return PageResult(url="https://journal.example/a", status=status, reason=reason, retrieved_at=NOW)


@pytest.mark.parametrize("reason", ["HTTP 403", "HTTP 406", "HTTP 429", "HTTP 503", "ReadTimeout",
                                    "no readable text", "bot check page"])
def test_block_type_failures_fall_back(reason):
    assert should_fall_back(failed(reason))


@pytest.mark.parametrize("reason", ["HTTP 404", "HTTP 410", "host not found",
                                    "unsupported content type application/zip", "page is larger than the size limit"])
def test_other_failures_do_not_fall_back(reason):
    assert not should_fall_back(failed(reason))


def test_pages_our_guard_blocked_never_fall_back():
    assert not should_fall_back(failed("HTTP 403", status="blocked"))


class FakeTavily:
    def __init__(self, extracted: dict[str, str]):
        self.extracted = extracted
        self.batches: list[list[str]] = []

    async def extract(self, urls, extract_depth, format):
        self.batches.append(list(urls))
        return {"results": [{"url": url, "raw_content": self.extracted[url]} for url in urls if url in self.extracted],
                "failed_results": [{"url": url, "error": "blocked"} for url in urls if url not in self.extracted]}


async def test_tavily_reader_batches_by_five_and_marks_pages():
    urls = [f"https://journal.example/{i}" for i in range(7)]
    client = FakeTavily({url: f"text {url}" for url in urls[:6]})
    reader = TavilyExtractReader("key", max_chars=100, client=client)
    pages = await reader.read_many(urls)
    assert [len(batch) for batch in client.batches] == [5, 2]
    assert reader.calls == 2
    assert pages[urls[0]].status == "ok" and pages[urls[0]].fetched_via == "tavily"
    assert pages[urls[6]].status == "failed"


class StubReader:
    def __init__(self, page: PageResult):
        self.page = page

    async def read(self, url: str) -> PageResult:
        return self.page


async def test_fallback_reader_uses_tavily_only_for_block_type_failures():
    url = "https://journal.example/a"
    tavily = TavilyExtractReader("key", max_chars=100, client=FakeTavily({url: "Recovered article text"}))
    recovered = await FallbackReader(StubReader(failed("HTTP 403")), tavily).read(url)
    assert recovered.status == "ok" and recovered.text == "Recovered article text"

    missing = await FallbackReader(StubReader(failed("HTTP 404")), tavily).read(url)
    assert missing.reason == "HTTP 404"
    assert tavily.calls == 1


async def test_fallback_reader_keeps_the_original_reason_when_both_fail():
    tavily = TavilyExtractReader("key", max_chars=100, client=FakeTavily({}))
    page = await FallbackReader(StubReader(failed("HTTP 406")), tavily).read("https://journal.example/a")
    assert (page.status, page.reason) == ("failed", "HTTP 406")
