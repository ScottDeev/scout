"""Recorded corpora and the replay tools used by evals and tests (TECH_SPEC §12.1).

A topic's corpus holds every search result and page captured when it was recorded.
In replay, the agent's queries won't match the recorded ones, so FixtureSearch ranks the whole
corpus against each query by word overlap. Same corpus + same query → same results, at no cost.
"""
import re
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel

from app.core.config import FIXTURES_DIR
from app.models.sources import PageResult, SearchResult
from app.tools.search import dedupe
from app.tools.urlguard import UrlGuard
from app.tools.urls import canonicalize

STOPWORDS = {
    "the", "and", "for", "are", "how", "what", "with", "from", "that", "this", "does", "did", "its",
    "into", "than", "have", "has", "was", "were", "which", "who", "why", "when", "can", "should", "about",
}


class RecordedSearch(BaseModel):
    query: str
    results: list[SearchResult]


class TopicCorpus(BaseModel):
    topic_id: str
    recorded_at: datetime
    searches: list[RecordedSearch]
    pages: dict[str, PageResult]                 # canonical URL → page

    @staticmethod
    def path_for(topic_id: str, kind: str = "real") -> Path:
        return FIXTURES_DIR / kind / f"{topic_id}.json"

    @classmethod
    def load(cls, path: Path) -> "TopicCorpus":
        return cls.model_validate_json(path.read_text(encoding="utf-8"))

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.model_dump_json(indent=2), encoding="utf-8")

    def documents(self) -> list[SearchResult]:
        return dedupe([result for search in self.searches for result in search.results])


def terms(text: str) -> set[str]:
    return {word for word in re.findall(r"[a-z0-9]+", text.lower()) if len(word) > 2 and word not in STOPWORDS}


class FixtureSearch:
    def __init__(self, corpus: TopicCorpus):
        self._corpus = corpus

    async def search(self, query: str, max_results: int = 5) -> list[SearchResult]:
        wanted = terms(query)
        scored = []
        for position, doc in enumerate(self._corpus.documents()):
            page = self._corpus.pages.get(doc.canonical_url)
            title_hits = len(wanted & terms(f"{doc.title} {doc.snippet}"))
            body_hits = len(wanted & terms(page.text)) if page and page.status == "ok" else 0
            score = 2 * title_hits + body_hits
            if score > 0:
                scored.append((-score, position, doc))
        scored.sort(key=lambda item: (item[0], item[1]))
        return [doc.model_copy(update={"rank": rank})
                for rank, (_, _, doc) in enumerate(scored[:max_results], start=1)]


class FixtureReader:
    def __init__(self, corpus: TopicCorpus, guard: UrlGuard | None = None):
        self._corpus = corpus
        self._guard = guard

    async def read(self, url: str) -> PageResult:
        page = self._corpus.pages.get(canonicalize(url))
        if self._guard and not self._guard.is_allowed(url):
            return PageResult(url=url, status="blocked", reason="not returned by a search in this run",
                              retrieved_at=self._corpus.recorded_at)
        if page is None:
            return PageResult(url=url, status="failed", reason="not in the recorded corpus",
                              retrieved_at=self._corpus.recorded_at)
        return page.model_copy()
