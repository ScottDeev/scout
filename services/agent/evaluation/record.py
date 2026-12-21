"""Record real topics as replayable corpora: Tavily searches + our own page reading (TECH_SPEC §12.1).

Run from services/agent/:
    uv run -m evaluation.record --list                 # topics and their Tavily credit cost; spends nothing
    uv run -m evaluation.record ng-pharmacovigilance   # record one topic
    uv run -m evaluation.record --all                  # record every real topic not yet recorded
    uv run -m evaluation.record <id> --force           # re-record (spends credits again)
    uv run -m evaluation.record --all --reread-failed  # repair existing corpora: no searches, few credits
    uv run -m evaluation.record --all --reread-failed --no-tavily   # repair with free readers only

Cost: 1 Tavily credit per seed query. Our own page reading is free. Pages that refuse automated clients
are retried through Tavily Extract, about 1 credit per 5 pages. Corpora go to evaluation/fixtures/real/,
which is git-ignored because it holds copies of other people's pages.
"""
import argparse
import asyncio
import logging
from collections import Counter
from datetime import UTC, datetime

from app.core.config import Settings, get_settings
from app.models.sources import PageResult
from app.tools.fallback import TavilyExtractReader, should_fall_back
from app.tools.fixtures import RecordedSearch, TopicCorpus
from app.tools.literature import NcbiReader, RoutingReader
from app.tools.reader import HttpReader, looks_like_bot_check
from app.tools.search import TavilySearch, dedupe
from app.tools.urlguard import UrlGuard
from evaluation.topics import Topic, load_topics

RESULTS_PER_QUERY = 5
CONCURRENT_READS = 4

logger = logging.getLogger("record")


async def read_all(urls: list[str], guard: UrlGuard, settings: Settings,
                   tavily: TavilyExtractReader | None) -> dict[str, PageResult]:
    """Our readers first (NCBI's API for PubMed/PMC, HTTP for the rest), a few at a time;
    then one batched Tavily pass over the block-type failures."""
    http, ncbi = HttpReader(guard, settings), NcbiReader(guard, settings)
    reader = RoutingReader(ncbi, http)
    limit = asyncio.Semaphore(CONCURRENT_READS)

    async def read(url: str) -> PageResult:
        async with limit:
            return await reader.read(url)

    try:
        pages = dict(zip(urls, await asyncio.gather(*(read(url) for url in urls)), strict=True))
    finally:
        await http.aclose()
        await ncbi.aclose()
    retry = [url for url, page in pages.items() if should_fall_back(page)]
    if retry and tavily:
        for url, page in (await tavily.read_many(retry)).items():
            if page.status == "ok":
                pages[url] = page
    return pages


async def record_topic(topic: Topic, search: TavilySearch, tavily: TavilyExtractReader | None) -> TopicCorpus:
    guard = UrlGuard()
    searches = []
    for query in topic.seed_queries:
        results = await search.search(query, max_results=RESULTS_PER_QUERY)
        searches.append(RecordedSearch(query=query, results=results))
        for result in results:
            guard.allow(result.url)
        logger.info("  %-70s %d results", query[:70], len(results))

    documents = dedupe([result for recorded in searches for result in recorded.results])
    pages = await read_all([doc.url for doc in documents], guard, get_settings(), tavily)
    return TopicCorpus(
        topic_id=topic.id,
        recorded_at=datetime.now(UTC),
        searches=searches,
        pages={doc.canonical_url: pages[doc.url] for doc in documents},
    )


async def reread_failed(corpus: TopicCorpus, tavily: TavilyExtractReader | None) -> int:
    """Re-read the unreadable pages of a saved corpus. No searches. Returns how many were repaired."""
    guard = UrlGuard()
    for doc in corpus.documents():
        guard.allow(doc.url)
    # Everything not readable, plus bot-check pages saved as "ok" before detection existed.
    # Pages our guard blocked are simply blocked again.
    failed = {page.url: key for key, page in corpus.pages.items()
              if page.status != "ok" or looks_like_bot_check(page.title, page.text)}
    pages = await read_all(list(failed), guard, get_settings(), tavily)
    for url, page in pages.items():
        corpus.pages[failed[url]] = page
    return sum(page.status == "ok" for page in pages.values())


def summarize(corpus: TopicCorpus) -> str:
    statuses = Counter(page.status for page in corpus.pages.values())
    via_tavily = sum(page.fetched_via == "tavily" for page in corpus.pages.values())
    chars = sum(len(page.text) for page in corpus.pages.values())
    return (f"{len(corpus.searches)} searches · {len(corpus.pages)} unique pages · "
            f"ok {statuses['ok']} ({via_tavily} via Tavily) / failed {statuses['failed']} / "
            f"blocked {statuses['blocked']} · {chars:,} chars kept")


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
    parser.add_argument("--reread-failed", action="store_true",
                        help="repair existing corpora: re-read failed pages only, no searches")
    parser.add_argument("--no-tavily", action="store_true", help="don't use the paid Tavily Extract fallback")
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
    key = settings.tavily_api_key.get_secret_value()
    search = TavilySearch(key)
    tavily = None if args.no_tavily else TavilyExtractReader(key, settings.page_max_chars)

    if args.reread_failed:
        for topic in chosen:
            path = TopicCorpus.path_for(topic.id)
            if not path.exists():
                logger.info("%s: not recorded yet, skipped", topic.id)
                continue
            corpus = TopicCorpus.load(path)
            repaired = await reread_failed(corpus, tavily)
            corpus.save(path)
            logger.info("%s: repaired %d · %s", topic.id, repaired, summarize(corpus))
        logger.info("\nTavily Extract calls: %d (about 1 credit each)", tavily.calls if tavily else 0)
        return

    for topic in chosen:
        path = TopicCorpus.path_for(topic.id)
        if path.exists() and not args.force:
            logger.info("%s: already recorded (use --force to redo)", topic.id)
            continue
        if not topic.seed_queries:
            logger.info("%s: no seed_queries, skipped", topic.id)
            continue
        logger.info("%s: %d searches", topic.id, len(topic.seed_queries))
        corpus = await record_topic(topic, search, tavily)
        corpus.save(path)
        logger.info("%s: %s\n", topic.id, summarize(corpus))
    logger.info("Tavily Extract calls: %d (about 1 credit each)", tavily.calls if tavily else 0)


if __name__ == "__main__":
    asyncio.run(main())
