"""Which model plays which role (TECH_SPEC §5.1). The only place model IDs live.

IDs are pinned versions, not "-latest" aliases, so eval results stay comparable over time.
Checked against the models our keys can use on 2026-12-21 (scripts/check_keys.py).
"""
from typing import Literal

Role = Literal["planner", "writer", "worker", "assessor", "fallback", "judge"]

# Free mode: "provider:model" strings for langchain's init_chat_model
FREE_MODELS: dict[Role, str] = {
    "planner": "google_genai:gemini-3.8-flash",       # about 2 calls per run: plan and report
    "writer": "google_genai:gemini-3.8-flash",
    "worker": "google_genai:gemini-3.5-flash-lite",   # the many calls: research and evidence extraction
    "assessor": "google_genai:gemini-3.5-flash-lite",
    "fallback": "mistralai:mistral-small-2603",       # used when Gemini returns a rate-limit error
    "judge": "mistralai:mistral-medium-2604",         # evals only; a different provider from the judged models
}
