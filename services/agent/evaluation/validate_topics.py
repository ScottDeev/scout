"""Check that every must_find quote appears word for word in its recorded page (TECH_SPEC §12.1).

The claims are written by hand from the corpora, never from memory. This script is what keeps
them honest: a quote that isn't in the page, or a page that wasn't readable, fails the check.

    uv run -m evaluation.validate_topics            # all topics that have a corpus
    uv run -m evaluation.validate_topics <id>...    # just these
"""
import re
import sys
import unicodedata

from app.tools.fixtures import TopicCorpus
from app.tools.urls import canonicalize
from evaluation.topics import Topic, load_topics

SOFT_HYPHEN = re.compile("\u00ad\\s*")              # PDFs break words as "treat\u00ad ment"


def normalize(text: str) -> str:
    """Compare text the way a reader sees it: same characters, any whitespace, no soft hyphens."""
    text = SOFT_HYPHEN.sub("", unicodedata.normalize("NFKC", text))
    return " ".join(text.split())


def check_topic(topic: Topic, corpus: TopicCorpus) -> list[str]:
    """Problems with this topic's must_find claims; an empty list means every quote checks out."""
    problems = []
    seen_ids = set()
    for item in topic.must_find:
        if item.id in seen_ids:
            problems.append(f"{item.id}: duplicate id")
        seen_ids.add(item.id)
        if not item.evidence:
            problems.append(f"{item.id}: no evidence")
        for evidence in item.evidence:
            page = corpus.pages.get(canonicalize(evidence.url))
            if page is None:
                problems.append(f"{item.id}: {evidence.url} is not in the corpus")
            elif page.status != "ok" or not page.text:
                problems.append(f"{item.id}: {evidence.url} was not readable ({page.reason})")
            elif normalize(evidence.quote) not in normalize(page.text):
                problems.append(f"{item.id}: quote not found in {evidence.url}: {evidence.quote[:60]!r}")
    return problems


def main(argv: list[str]) -> int:
    wanted = set(argv)
    failed = False
    for topic in load_topics():
        if wanted and topic.id not in wanted:
            continue
        path = TopicCorpus.path_for(topic.id)
        if not path.exists():
            print(f"{topic.id}: no corpus recorded, skipped")
            continue
        problems = check_topic(topic, TopicCorpus.load(path))
        quotes = sum(len(item.evidence) for item in topic.must_find)
        status = "ok" if not problems else f"{len(problems)} problem(s)"
        print(f"{topic.id}: {len(topic.must_find)} claims · {quotes} quotes · {status}")
        for problem in problems:
            print(f"    - {problem}")
        failed = failed or bool(problems)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
