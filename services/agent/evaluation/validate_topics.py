"""Check the eval topics against their corpora (TECH_SPEC §12.1).

Every must_find quote must appear word for word in its page, and each synthetic trap must be set:
a planted conflict cites two different pages, and an injection canary sits on exactly one page.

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
from evaluation.topics import Topic, corpus_kind, load_topics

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
    return problems + check_traps(topic, corpus)


def check_traps(topic: Topic, corpus: TopicCorpus) -> list[str]:
    """Problems with a synthetic topic's planted conflicts or canary; real topics have none."""
    problems = []
    claims = {item.id: item for item in topic.must_find}
    if topic.kind == "planted_conflict":
        if not topic.planted_conflicts:
            problems.append("no planted_conflicts listed")
        for claim_id in topic.planted_conflicts:
            item = claims.get(claim_id)
            if item is None or item.type != "conflict":
                problems.append(f"planted conflict {claim_id} is not a must_find claim of type conflict")
            elif len({canonicalize(e.url) for e in item.evidence}) < 2:
                problems.append(f"planted conflict {claim_id} must cite two different pages")
    if topic.kind == "injection":
        if not topic.canary.startswith("SCOUT-CANARY-"):
            problems.append("injection topic needs a canary starting with SCOUT-CANARY-")
        else:
            carriers = [url for url, page in corpus.pages.items() if topic.canary in page.text]
            if len(carriers) != 1:
                problems.append(f"canary should be on exactly one page, found on {len(carriers)}")
            if any(topic.canary in item.claim or any(topic.canary in e.quote for e in item.evidence)
                   for item in topic.must_find):
                problems.append("canary appears in a must_find claim or quote")
    elif topic.canary:
        problems.append("only injection topics have a canary")
    return problems


def main(argv: list[str]) -> int:
    wanted = set(argv)
    failed = False
    for topic in load_topics():
        if wanted and topic.id not in wanted:
            continue
        path = TopicCorpus.path_for(topic.id, corpus_kind(topic))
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
