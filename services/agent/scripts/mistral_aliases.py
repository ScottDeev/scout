"""Which pinned Mistral version each "-latest" name points to. Free: it only lists models.

    uv run -m scripts.mistral_aliases

The console's Limits page shows "-latest" names; policy.py pins versions such as mistral-medium-2604.
If a pinned ID is listed as an alias of the same model as the "-latest" name, they share limits.
"""
import asyncio
import sys

import httpx

from app.core.config import get_settings
from app.llm.policy import FREE_MODELS
from scripts.check_keys import MISTRAL_MODELS_URL

FAMILIES = ("mistral-small", "mistral-medium")


def related(models: list[dict]) -> list[dict]:
    return [m for m in models if any(m.get("id", "").startswith(f) for f in FAMILIES)]


def describe(model: dict) -> str:
    aliases = ", ".join(sorted(model.get("aliases") or [])) or "none"
    deprecated = f" · deprecated {model['deprecation']}" if model.get("deprecation") else ""
    return f"{model['id']}: aliases {aliases}{deprecated}"


def pinned_status(models: list[dict], pinned: str) -> str:
    """Does the pinned ID sit in the same model entry (id or aliases) as its family's -latest name?"""
    family = pinned.rsplit("-", 1)[0]
    for model in models:
        names = {model.get("id"), *(model.get("aliases") or [])}
        if pinned in names:
            latest = f"{family}-latest"
            verdict = f"same model as {latest}" if latest in names else f"NOT the current {latest}"
            return f"{pinned}: {verdict}"
    return f"{pinned}: not listed for this key"


async def main() -> int:
    settings = get_settings()
    if settings.mistral_api_key is None:
        print("MISTRAL_API_KEY missing from services/agent/.env")
        return 1
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.get(MISTRAL_MODELS_URL,
                                    headers={"Authorization": f"Bearer {settings.mistral_api_key.get_secret_value()}"})
        response.raise_for_status()
    models = related(response.json().get("data", []))
    for model in sorted(models, key=lambda m: m["id"]):
        print(describe(model))
    print()
    for role in ("fallback", "judge"):
        print(f"{role}: {pinned_status(models, FREE_MODELS[role].split(':', 1)[1])}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
