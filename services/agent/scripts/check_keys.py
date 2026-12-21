"""Check that each key in services/agent/.env works, without printing any key.

Run from services/agent/:
    uv run -m scripts.check_keys            # Gemini, Mistral, Langfuse: free calls (model lists, auth check)
    uv run -m scripts.check_keys --tavily   # also one Tavily search: costs 1 credit

The Gemini and Mistral checks list the models your key can use, so we can pick exact model IDs
for app/llm/policy.py. They make no generation calls, so they don't use any daily request quota.
"""
import argparse
import asyncio
from collections.abc import Awaitable, Callable

import httpx
from langfuse import Langfuse

from app.core.config import Settings, get_settings
from app.tools.search import TavilySearch

GEMINI_MODELS_URL = "https://generativelanguage.googleapis.com/v1beta/models"
MISTRAL_MODELS_URL = "https://api.mistral.ai/v1/models"


async def check_gemini(client: httpx.AsyncClient, settings: Settings) -> str:
    key = settings.gemini_api_key.get_secret_value()
    names, page_token = [], None
    while True:
        params = {"pageSize": 1000} | ({"pageToken": page_token} if page_token else {})
        response = await client.get(GEMINI_MODELS_URL, headers={"x-goog-api-key": key}, params=params)
        response.raise_for_status()
        data = response.json()
        names += [model["name"].removeprefix("models/") for model in data.get("models", [])
                  if "generateContent" in model.get("supportedGenerationMethods", [])]
        page_token = data.get("nextPageToken")
        if not page_token:
            break
    flash = sorted(name for name in names if "flash" in name)
    return f"ok · {len(names)} text models · flash models: {', '.join(flash) or 'none'}"


async def check_mistral(client: httpx.AsyncClient, settings: Settings) -> str:
    key = settings.mistral_api_key.get_secret_value()
    response = await client.get(MISTRAL_MODELS_URL, headers={"Authorization": f"Bearer {key}"})
    response.raise_for_status()
    ids = sorted({model["id"] for model in response.json().get("data", [])
                  if any(size in model["id"] for size in ("small", "medium", "large", "ministral"))})
    return f"ok · chat models: {', '.join(ids) or 'none'}"


async def check_langfuse(settings: Settings) -> str:
    langfuse = Langfuse(public_key=settings.langfuse_public_key,
                        secret_key=settings.langfuse_secret_key.get_secret_value(),
                        host=settings.langfuse_host)
    try:
        authenticated = await asyncio.to_thread(langfuse.auth_check)
    finally:
        langfuse.shutdown()
    return f"ok · {settings.langfuse_host}" if authenticated else "failed · auth_check returned False"


async def check_tavily(settings: Settings) -> str:
    results = await TavilySearch(settings.tavily_api_key.get_secret_value()).search(
        "NAFDAC pharmacovigilance Nigeria", max_results=1)
    return f"ok · 1 credit used · {len(results)} result"


async def run_check(name: str, configured: bool, check: Callable[[], Awaitable[str]]) -> None:
    if not configured:
        print(f"{name:<9} missing in .env")
        return
    try:
        print(f"{name:<9} {await check()}")
    except httpx.HTTPStatusError as error:
        print(f"{name:<9} failed · HTTP {error.response.status_code} (wrong key, or the API isn't enabled)")
    except Exception as error:                                   # report and carry on with the other checks
        print(f"{name:<9} failed · {error.__class__.__name__}")


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--tavily", action="store_true", help="also run one Tavily search (1 credit)")
    args = parser.parse_args()
    settings = get_settings()

    async with httpx.AsyncClient(timeout=20) as client:
        await run_check("Gemini", settings.gemini_api_key is not None, lambda: check_gemini(client, settings))
        await run_check("Mistral", settings.mistral_api_key is not None, lambda: check_mistral(client, settings))
    await run_check("Langfuse", bool(settings.langfuse_public_key and settings.langfuse_secret_key),
                    lambda: check_langfuse(settings))
    if args.tavily:
        await run_check("Tavily", settings.tavily_api_key is not None, lambda: check_tavily(settings))
    else:
        print(f"{'Tavily':<9} {'set' if settings.tavily_api_key else 'missing'} in .env "
              "(not called; add --tavily to spend 1 credit on a real check)")


if __name__ == "__main__":
    asyncio.run(main())
