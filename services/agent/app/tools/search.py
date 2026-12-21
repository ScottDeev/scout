"""web_search: the SearchProvider interface and its Tavily implementation (TECH_SPEC §6.1)."""
from typing import Any, Protocol

from tavily import AsyncTavilyClient

from app.models.sources import SearchResult
from app.tools.urls import canonicalize, domain_of


class SearchProvider(Protocol):
    async def search(self, query: str, max_results: int = 5) -> list[SearchResult]: ...


class TavilySearch:
    """Basic-depth Tavily search: 1 credit per call."""

    def __init__(self, api_key: str, client: AsyncTavilyClient | None = None):
        self._client = client or AsyncTavilyClient(api_key=api_key)

    async def search(self, query: str, max_results: int = 5) -> list[SearchResult]:
        response = await self._client.search(query=query, search_depth="basic", max_results=max_results)
        return [to_search_result(item, rank) for rank, item in enumerate(response.get("results", []), start=1)]


def to_search_result(item: dict[str, Any], rank: int) -> SearchResult:
    url = item["url"]
    return SearchResult(
        title=item.get("title") or url,
        url=url,
        canonical_url=canonicalize(url),
        domain=domain_of(url),
        snippet=(item.get("content") or "")[:500],
        published_at=item.get("published_date"),
        rank=rank,
    )


def dedupe(results: list[SearchResult]) -> list[SearchResult]:
    """Keep the first result for each canonical URL, in order."""
    seen: set[str] = set()
    unique = []
    for result in results:
        if result.canonical_url not in seen:
            seen.add(result.canonical_url)
            unique.append(result)
    return unique
