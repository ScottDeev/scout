"""Which model plays which role (TECH_SPEC §5.1). The only place model IDs live.

IDs are pinned versions, not "-latest" aliases, so eval results stay comparable over time.
Checked against the models our keys can use on 2026-12-21 (scripts/check_keys.py).
2026-12-22: planner and writer moved from gemini-3.8-flash to gemini-3.6-flash. On the free tier,
3.8 returned 503 "high demand" for over an hour, 3.5 needed three retries, 3.6 answered first time.
2026-12-28: Mistral dropped. Its free API is gone (generation returns 402, code 2314; docs: Free mode is
Vibe only, the API needs prepaid credits). The fallback is now per role, and the judge moved to Groq.
"""
from dataclasses import dataclass
from typing import Literal

Role = Literal["planner", "writer", "worker", "assessor", "judge"]

# Free mode: "provider:model" strings for langchain's init_chat_model
FREE_MODELS: dict[Role, str] = {
    "planner": "google_genai:gemini-3.6-flash",       # about 2 calls per run: plan and report
    "writer": "google_genai:gemini-3.6-flash",
    "worker": "google_genai:gemini-3.5-flash-lite",   # the many calls: research and evidence extraction
    "assessor": "google_genai:gemini-3.5-flash-lite",
    "judge": "groq:openai/gpt-oss-120b",              # evals only; another provider and model family
}

# When the primary is rate limited or stays overloaded (app/llm/fallback.py). Small prompts go to Groq, a
# different provider, which also covers a Google outage. Agent prompts (8-10k tokens with pages) exceed
# Groq's free 8K tokens a minute, so agents fall back to another Gemini model, with its own quota.
FALLBACK_MODELS: dict[Role, str] = {
    "planner": "groq:openai/gpt-oss-120b",
    "writer": "groq:openai/gpt-oss-120b",
    "assessor": "groq:openai/gpt-oss-120b",
    "worker": "google_genai:gemini-3.1-flash-lite",
}


@dataclass(frozen=True)
class ModelLimits:
    """Free-tier limits for one model, read from the consoles (TECH_SPEC §5.2)."""
    rpm: int                  # requests per minute
    rpd: int | None           # requests per day; None = no daily cap
    tpm: int                  # tokens per minute


# Read from AI Studio on 2026-12-23 (the 3.x models); 3.1 Flash-Lite limits are a guess until read from the console
# (2.5 Flash-Lite returned 404 "no longer available to new users" on 2026-12-28), and from the
# Groq console on 2026-12-28.
FREE_LIMITS: dict[str, ModelLimits] = {
    "google_genai:gemini-3.6-flash": ModelLimits(rpm=5, rpd=20, tpm=250_000),
    "google_genai:gemini-3.5-flash-lite": ModelLimits(rpm=15, rpd=500, tpm=250_000),
    "google_genai:gemini-3.1-flash-lite": ModelLimits(rpm=10, rpd=20, tpm=250_000),
    "groq:openai/gpt-oss-120b": ModelLimits(rpm=10, rpd=100, tpm=8_000),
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
