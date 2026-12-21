"""Record real topics as replayable corpora: Tavily searches + our own page reading (TECH_SPEC §12.1).

Run from services/agent/:
    uv run -m evaluation.record --list                 # topics and their Tavily credit cost; spends nothing
    uv run -m evaluation.record ng-pharmacovigilance   # record one topic
    uv run -m evaluation.record --all                  # record every real topic not yet recorded
    uv run -m evaluation.record <id> --force           # re-record (spends credits again)

Cost: 1 Tavily credit per seed query. Page reading is free. Corpora go to evaluation/fixtures/real/,
which is git-ignored because it holds copies of other people's pages.
"""
import argparse
import asyncio
import logging
from collections import Counter
from datetime import UTC, datetime

from app.core.config import get_settings
from app.tools.fixtures import RecordedSearch, TopicCorpus
from app.tools.reader import HttpReader
from app.tools.search import TavilySearch, dedupe
from app.tools.urlguard import UrlGuard
from evaluation.topics import Topic, load_topics

RESULTS_PER_QUERY = 5
CONCURRENT_READS = 4

logger = logging.getLogger("record")


async def record_topic(topic: Topic, search: TavilySearch) -> TopicCorpus:
    guard = UrlGuard()
    reader = HttpReader(guard, get_settings())
    searches = []
    for query in topic.seed_queries:
        results = await search.search(query, max_results=RESULTS_PER_QUERY)
        searches.append(RecordedSearch(query=query, results=results))
        for result in results:
            guard.allow(result.url)
        logger.info("  %-70s %d results", query[:70], len(results))

    documents = dedupe([result for recorded in searches for result in recorded.results])
    limit = asyncio.Semaphore(CONCURRENT_READS)

    async def read(url: str):
        async with limit:
            return await reader.read(url)

    try:
        pages = await asyncio.gather(*(read(doc.url) for doc in documents))
    finally:
        await reader.aclose()
    return TopicCorpus(
        topic_id=topic.id,
        recorded_at=datetime.now(UTC),
        searches=searches,
        pages={doc.canonical_url: page for doc, page in zip(documents, pages, strict=True)},
    )


def summarize(corpus: TopicCorpus) -> str:
    statuses = Counter(page.status for page in corpus.pages.values())
    chars = sum(len(page.text) for page in corpus.pages.values())
    return (f"{len(corpus.searches)} searches · {len(corpus.pages)} unique pages · "
            f"ok {statuses['ok']} / failed {statuses['failed']} / blocked {statuses['blocked']} · "
            f"{chars:,} chars kept")


def print_topic_list(topics: list[Topic]) -> None:
    total = 0
    for topic in topics:
        recorded = TopicCorpus.path_for(topic.id).exists()
        cost = 0 if recorded else len(topic.seed_queries)
        total += cost
        state = "recorded" if recorded else f"{cost} credits"
        print(f"{topic.id:<40} {len(topic.seed_queries)} queries  {state}")
    print(f"\nRecording everything not yet recorded would use {total} Tavily credits.")


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("topic_ids", nargs="*")
    parser.add_argument("--all", action="store_true", help="every real topic not yet recorded")
    parser.add_argument("--list", action="store_true", help="show topics and credit cost, then stop")
    parser.add_argument("--force", action="store_true", help="re-record topics that already have a corpus")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    real = [topic for topic in load_topics() if topic.kind == "real"]
    if args.list or not (args.all or args.topic_ids):
        print_topic_list(real)
        return

    by_id = {topic.id: topic for topic in real}
    unknown = [topic_id for topic_id in args.topic_ids if topic_id not in by_id]
    if unknown:
        raise SystemExit(f"Unknown or non-real topic ids: {', '.join(unknown)}")
    chosen = real if args.all else [by_id[topic_id] for topic_id in args.topic_ids]

    settings = get_settings()
    if settings.tavily_api_key is None:
        raise SystemExit("TAVILY_API_KEY is not set in services/agent/.env")
    search = TavilySearch(settings.tavily_api_key.get_secret_value())

    for topic in chosen:
        path = TopicCorpus.path_for(topic.id)
        if path.exists() and not args.force:
            logger.info("%s: already recorded (use --force to redo)", topic.id)
            continue
        if not topic.seed_queries:
            logger.info("%s: no seed_queries, skipped", topic.id)
            continue
        logger.info("%s: %d searches", topic.id, len(topic.seed_queries))
        corpus = await record_topic(topic, search)
        corpus.save(path)
        logger.info("%s: %s\n", topic.id, summarize(corpus))


if __name__ == "__main__":
    asyncio.run(main())
