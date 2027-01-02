"""Check an own key with one tiny call before a run is queued (TECH_SPEC §11.3).

One generation on the cheap model, a reply of a few tokens. It catches a wrong key, a model the key can't use
and an account without credit in seconds, instead of minutes into a run. It generates rather than listing
models, because listing can work on an account that can't generate (what happened with Mistral, EXPERIMENTS
008). It costs the user a fraction of a cent.

The messages never include the provider's error text: it's the usual place a key gets echoed back.
"""
import asyncio

from app.llm.models import own_model
from app.runner.keys import OwnKey

TIMEOUT_SECONDS = 20


class KeyRejected(Exception):
    def __init__(self, reason: str, message: str):
        super().__init__(message)
        self.reason, self.message = reason, message


def classify(error: BaseException, own: OwnKey) -> KeyRejected:
    text = f"{type(error).__name__} {error}".lower()
    name = {"google_genai": "Google", "openai": "OpenAI", "anthropic": "Anthropic", "groq": "Groq"}[own.provider]
    if any(s in text for s in ("401", "403", "api key", "api_key", "unauthorized", "permission", "authentication")):
        return KeyRejected("key_rejected", f"{name} rejected this key. Check it and try again.")
    if any(s in text for s in ("404", "not found", "not_found", "does not exist")):
        return KeyRejected("model_unavailable", f"This key can't use {own.cheap} or it doesn't exist. "
                                                "Choose another model.")
    if any(s in text for s in ("402", "429", "quota", "credit", "billing", "rate limit", "resource_exhausted")):
        return KeyRejected("key_limited", f"{name} accepted the key but refused the call: it's out of quota "
                                          "or credit, or rate limited.")
    return KeyRejected("key_check_failed", f"Couldn't check the key with {name} ({type(error).__name__}). "
                                           "Try again in a minute.")


async def check_own_key(own: OwnKey) -> None:
    """Raises KeyRejected if the key can't generate with its cheap model."""
    try:
        model = own_model(own.provider, own.cheap, own.key, max_tokens=5)
        async with asyncio.timeout(TIMEOUT_SECONDS):
            await model.ainvoke("Reply with: ok")
    except KeyRejected:
        raise
    except TimeoutError:
        raise KeyRejected("key_check_failed", "The provider didn't answer within 20 seconds. Try again.") from None
    except Exception as error:
        raise classify(error, own) from None
