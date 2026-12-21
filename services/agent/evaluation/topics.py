"""The eval topics in topics.jsonl (TECH_SPEC §12.1)."""
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.core.config import EVALUATION_DIR

TOPICS_PATH = EVALUATION_DIR / "topics.jsonl"


class Topic(BaseModel):
    model_config = ConfigDict(extra="allow")          # must_find, planted_conflicts, canary... grow in later phases

    id: str
    kind: Literal["real", "planted_conflict", "injection"]
    depth: Literal["quick", "standard", "deep"]
    objective: str
    seed_queries: list[str] = []
    notes: str = ""


def load_topics() -> list[Topic]:
    lines = TOPICS_PATH.read_text(encoding="utf-8").splitlines()
    return [Topic.model_validate_json(line) for line in lines if line.strip()]
