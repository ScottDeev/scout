"""The claim-support judge: Groq gpt-oss-120b grades several pairs per call (TECH_SPEC §12.3).

A different model family from the Gemini models that wrote the reports, so the writer isn't grading itself.
Before its numbers mean anything it is calibrated against hand labels (evaluation/calibrate.py).
"""
from __future__ import annotations

import hashlib
from typing import Literal

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from app.graph.prompts import JUDGE_SYSTEM_PROMPT
from app.llm.errors import call_with_retries
from evaluation.claims import ClaimPair

Verdict = Literal["supported", "partial", "unsupported"]
VERDICTS: tuple[Verdict, ...] = ("supported", "partial", "unsupported")
# Recorded with every verdict, so a result can be traced to the exact rubric that produced it.
PROMPT_VERSION = hashlib.sha256(JUDGE_SYSTEM_PROMPT.encode()).hexdigest()[:8]


class JudgedPair(BaseModel):
    pair_id: str
    verdict: Verdict
    reason: str = Field(description="At most one sentence: what is missing or added, if anything.")


class JudgeBatch(BaseModel):
    """One verdict per pair id."""
    items: list[JudgedPair]


def judge_messages(pairs: list[ClaimPair]) -> list:
    blocks = []
    for pair in pairs:
        quotes = "\n".join(f'  quote [{c.number}] ({c.domain}): "{c.quote}"' for c in pair.citations)
        blocks.append(f"pair id: {pair.id}\nsentence: {pair.sentence}\n{quotes}")
    return [SystemMessage(JUDGE_SYSTEM_PROMPT),
            HumanMessage("Judge each pair.\n\n" + "\n\n".join(blocks))]


async def judge_batch(model, pairs: list[ClaimPair], config: dict | None = None,
                      delay: float = 10.0) -> tuple[dict[str, JudgedPair], dict]:
    """Verdicts keyed by pair id (pairs the model skipped are absent), and token usage."""
    structured = model.with_structured_output(JudgeBatch, include_raw=True)
    out = await call_with_retries(lambda: structured.ainvoke(judge_messages(pairs), config=config or {}),
                                  delay=delay)
    parsed: JudgeBatch | None = out.get("parsed")
    usage = getattr(out.get("raw"), "usage_metadata", None) or {}
    wanted = {p.id for p in pairs}
    verdicts = {v.pair_id: v for v in (parsed.items if parsed else []) if v.pair_id in wanted}
    return verdicts, {"input_tokens": usage.get("input_tokens", 0), "output_tokens": usage.get("output_tokens", 0)}
