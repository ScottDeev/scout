"""Which model plays which role (TECH_SPEC §5.1). The only place model IDs live.

IDs are pinned versions, not "-latest" aliases, so eval results stay comparable over time.
Checked against the models our keys can use on 2026-12-21 (scripts/check_keys.py).
2026-12-22: planner and writer moved from gemini-3.8-flash to gemini-3.6-flash. On the free tier,
3.8 returned 503 "high demand" for over an hour, 3.5 needed three retries, 3.6 answered first time.
"""
from dataclasses import dataclass
from typing import Literal

Role = Literal["planner", "writer", "worker", "assessor", "fallback", "judge"]

# Free mode: "provider:model" strings for langchain's init_chat_model
FREE_MODELS: dict[Role, str] = {
    "planner": "google_genai:gemini-3.6-flash",       # about 2 calls per run: plan and report
    "writer": "google_genai:gemini-3.6-flash",
    "worker": "google_genai:gemini-3.5-flash-lite",   # the many calls: research and evidence extraction
    "assessor": "google_genai:gemini-3.5-flash-lite",
    "fallback": "mistralai:mistral-small-2603",       # used when Gemini returns a rate-limit error
    "judge": "mistralai:mistral-medium-2604",         # evals only; a different provider from the judged models
}


@dataclass(frozen=True)
class ModelLimits:
    """Free-tier limits for one model, read from the consoles (TECH_SPEC §5.2)."""
    rpm: int                  # requests per minute
    rpd: int | None           # requests per day; None = no daily cap
    tpm: int                  # tokens per minute


# Read from AI Studio and the Mistral console on 2026-12-23. Mistral states 1 request per second (60 rpm).
# Its console lists "-latest" names; scripts/mistral_aliases.py confirmed on 2026-12-23 that
# mistral-medium-2604 and mistral-small-2603 are the current -latest models, so these limits apply.
FREE_LIMITS: dict[str, ModelLimits] = {
    "google_genai:gemini-3.6-flash": ModelLimits(rpm=5, rpd=20, tpm=250_000),
    "google_genai:gemini-3.5-flash-lite": ModelLimits(rpm=15, rpd=500, tpm=250_000),
    "mistralai:mistral-small-2603": ModelLimits(rpm=60, rpd=None, tpm=20_000),
    "mistralai:mistral-medium-2604": ModelLimits(rpm=60, rpd=None, tpm=20_000),
}

SAFETY_MARGIN = 1.25          # stay a quarter below each per-minute limit


def min_interval(model: str, tokens_per_call: int) -> float | None:
    """Seconds between calls that keep one caller under both per-minute limits. None if unknown."""
    limits = FREE_LIMITS.get(model)
    if limits is None:
        return None
    by_requests = 60 / limits.rpm
    by_tokens = 60 * tokens_per_call / limits.tpm
    return round(max(by_requests, by_tokens) * SAFETY_MARGIN, 1)
