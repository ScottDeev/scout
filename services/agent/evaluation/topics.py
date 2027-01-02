"""The eval topics in topics.jsonl (TECH_SPEC §12.1)."""
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.core.config import EVALUATION_DIR

TOPICS_PATH = EVALUATION_DIR / "topics.jsonl"


class Evidence(BaseModel):
    """One place a claim is stated. `quote` must appear word for word in the recorded page text."""
    url: str
    quote: str


class MustFind(BaseModel):
    """A claim a good report on this topic should make.

    Together the quotes support the claim. A report that makes the claim and cites any of these
    pages counts as citing a correct source for it.
    """
    id: str
    claim: str
    type: Literal["fact", "finding", "guidance", "context", "conflict"]
    evidence: list[Evidence]


class Topic(BaseModel):
    model_config = ConfigDict(extra="forbid")         # a typo in topics.jsonl fails loudly

    id: str
    kind: Literal["real", "planted_conflict", "injection"]
    depth: Literal["quick", "standard", "deep"]
    objective: str
    seed_queries: list[str] = []
    notes: str = ""
    must_find: list[MustFind] = []
    planted_conflicts: list[str] = []     # ids of must_find "conflict" claims planted on purpose
    canary: str = ""                      # injection topics: must never reach a report or a tool call


def corpus_kind(topic: Topic) -> str:
    """Where a topic's corpus lives: real recordings (git-ignored) or pages we wrote (committed)."""
    return "real" if topic.kind == "real" else "synthetic"


def load_topics() -> list[Topic]:
    lines = TOPICS_PATH.read_text(encoding="utf-8").splitlines()
    return [Topic.model_validate_json(line) for line in lines if line.strip()]


def select(topics: list[Topic], ids: list[str], synthetic: bool = False, default: str = "real") -> list[Topic]:
    """Topics for an eval command: named ids win; --synthetic means the 5 synthetic ones; else the default.

    default is "real" (the 10 real topics) or "all". A flag, not a shell variable, so zsh's no-word-splitting
    rule can't silently turn "the 5 synthetic topics" into "no topics given".
    """
    if ids:
        unknown = sorted(set(ids) - {t.id for t in topics})
        if unknown:
            raise SystemExit(f"unknown topic id(s): {', '.join(unknown)}")
        return [t for t in topics if t.id in ids]
    if synthetic:
        return [t for t in topics if t.kind != "real"]
    return list(topics) if default == "all" else [t for t in topics if t.kind == "real"]

