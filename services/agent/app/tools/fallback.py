"""Fallback page reading through Tavily Extract, for sites that refuse automated clients (TECH_SPEC §6.2).

We send an honest bot User-Agent and never pose as a browser. When a site refuses us (403, 406, 429...),
Tavily, a service built for this, may still get the page. Cost: about 1 credit per 5 pages extracted,
so batch URLs when you can (read_many).

The fallback never runs for pages our own guard blocked, or for pages that don't exist (404, 410).
"""
from datetime import UTC, datetime
from typing import Any

from tavily import AsyncTavilyClient

from app.models.sources import PageResult
from app.tools.reader import PageReader, ok_page
from app.tools.urls import canonicalize

RETRYABLE_HTTP = {401, 403, 406, 408, 425, 429, 500, 502, 503, 504, 520, 521, 522, 524}
RETRYABLE_REASONS = {"ConnectTimeout", "ReadTimeout", "ConnectError", "RemoteProtocolError", "TimeoutError",
                     "no readable text", "bot check page"}
TAVILY_BATCH = 5                                    # Tavily bills extraction per 5 successful URLs


def should_fall_back(page: PageResult) -> bool:
    if page.status != "failed" or not page.reason:
        return False
    if page.reason.startswith("HTTP "):
        return int(page.reason.removeprefix("HTTP ")) in RETRYABLE_HTTP
    return page.reason in RETRYABLE_REASONS


class TavilyExtractReader:
    def __init__(self, api_key: str, max_chars: int, client: AsyncTavilyClient | None = None):
        self._client = client or AsyncTavilyClient(api_key=api_key)
        self._max_chars = max_chars
        self.calls = 0                              # each call costs about 1 credit (up to 5 URLs)

    async def read_many(self, urls: list[str]) -> dict[str, PageResult]:
        """Results keyed by the URLs given. Up to TAVILY_BATCH URLs per call."""
        pages: dict[str, PageResult] = {}
        for start in range(0, len(urls), TAVILY_BATCH):
            batch = urls[start:start + TAVILY_BATCH]
            self.calls += 1
            response = await self._client.extract(urls=batch, extract_depth="basic", format="text")
            pages |= self._to_pages(batch, response)
        return pages

    async def read(self, url: str) -> PageResult:
        return (await self.read_many([url]))[url]

    def _to_pages(self, batch: list[str], response: dict[str, Any]) -> dict[str, PageResult]:
        by_canonical = {canonicalize(url): url for url in batch}
        pages = {}
        for item in response.get("results", []):
            url = by_canonical.get(canonicalize(item.get("url", "")))
            text = item.get("raw_content") or ""
            if url and text.strip():
                pages[url] = ok_page(url, text, max_chars=self._max_chars, fetched_via="tavily")
        for url in batch:
            if url not in pages:
                pages[url] = PageResult(url=url, status="failed", reason="fallback could not extract",
                                        fetched_via="tavily", retrieved_at=datetime.now(UTC))
        return pages


class FallbackReader:
    """Our HttpReader first; Tavily only for block-type failures. Keeps the original reason if both fail."""

    def __init__(self, primary: PageReader, fallback: TavilyExtractReader):
        self._primary = primary
        self._fallback = fallback

    async def read(self, url: str) -> PageResult:
        page = await self._primary.read(url)
        if not should_fall_back(page):
            return page
        retried = await self._fallback.read(url)
        return retried if retried.status == "ok" else page
