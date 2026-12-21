"""Records produced by the research tools: search results and pages read."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

PageStatus = Literal["ok", "failed", "blocked"]
FetchedVia = Literal["http", "tavily"]


class SearchResult(BaseModel):
    title: str
    url: str
    canonical_url: str
    domain: str
    snippet: str = ""
    published_at: str | None = None          # as the provider gives it; often missing
    rank: int = Field(description="Position in the provider's results, starting at 1")


class PageResult(BaseModel):
    url: str                                 # the URL that was requested
    final_url: str | None = None             # after redirects
    status: PageStatus
    reason: str | None = None                # why it failed or was blocked
    title: str | None = None
    published_at: str | None = None
    text: str = ""                           # main text, truncated to page_max_chars
    char_count: int = 0                      # length before truncation
    content_hash: str | None = None
    fetched_via: FetchedVia = "http"         # "tavily" when the fallback reader got it (TECH_SPEC §6.2)
    retrieved_at: datetime
