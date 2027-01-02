"""Chat models per role, built with LangChain's init_chat_model (ADR 005)."""
from functools import lru_cache

from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel
from langchain_core.rate_limiters import InMemoryRateLimiter
from pydantic import SecretStr

from app.core.config import Settings, get_settings
from app.llm.policy import FALLBACK_MODELS, FREE_LIMITS, FREE_MODELS, SAFETY_MARGIN, Role

TIMEOUT_SECONDS = 300         # B0 answers took 27-65 s; the largest prompt passed 120 s
MAX_RETRIES = 1               # rate limits are handled by our callers, not by silent library retries


class MissingKey(RuntimeError):
    pass


@lru_cache
def rate_limiter(model_id: str) -> InMemoryRateLimiter | None:
    """One token bucket per model, shared by every caller in this process (TECH_SPEC §5.2).

    Holds requests per minute below the free limit. The daily cap is counted elsewhere.
    """
    limits = FREE_LIMITS.get(model_id)
    if limits is None:
        return None
    return InMemoryRateLimiter(requests_per_second=limits.rpm / 60 / SAFETY_MARGIN,
                               check_every_n_seconds=0.2, max_bucket_size=1)


def chat_model(role: Role, settings: Settings | None = None, model: str | None = None) -> BaseChatModel:
    """The free-mode model for a role, with the server's key. Own-key models come in Phase 5.

    `model` overrides the role's model ("provider:model"); evals use it to compare models.
    """
    settings = settings or get_settings()
    model_id = model or FREE_MODELS[role]
    provider = model_id.split(":", 1)[0]
    if provider == "google_genai":
        key, key_arg = settings.gemini_api_key, "google_api_key"
    elif provider == "mistralai":
        key, key_arg = settings.mistral_api_key, "mistral_api_key"
    elif provider == "groq":
        key, key_arg = settings.groq_api_key, "api_key"
    else:
        raise ValueError(f"no key mapping for provider {provider}")
    if key is None:
        raise MissingKey(f"{role} needs a key for {provider} in services/agent/.env")
    return init_chat_model(model_id, timeout=TIMEOUT_SECONDS, max_retries=MAX_RETRIES,
                           rate_limiter=rate_limiter(model_id), **{key_arg: key.get_secret_value()})


def model_id(role: Role) -> str:
    return FREE_MODELS[role]


def fallback_model(role: Role, settings: Settings | None = None) -> BaseChatModel | None:
    """The role's fallback, or None if the role has none (the judge) or its key is missing."""
    if role not in FALLBACK_MODELS:
        return None
    try:
        return chat_model(role, settings, model=FALLBACK_MODELS[role])
    except MissingKey:
        return None


OWN_KEY_ARG = {"google_genai": "google_api_key", "openai": "api_key", "anthropic": "api_key", "groq": "api_key"}


def own_model(provider: str, model: str, key: SecretStr, **kwargs) -> BaseChatModel:
    """A model on the user's own key (TECH_SPEC §11.3). No shared rate limiter: the limits are the user's.

    The key goes straight into the client object, which lives only in this run's context: never in graph
    state, checkpoints, events or traces.
    """
    if provider not in OWN_KEY_ARG:
        raise ValueError(f"unsupported provider {provider}")
    return init_chat_model(f"{provider}:{model}", timeout=TIMEOUT_SECONDS, max_retries=MAX_RETRIES,
                           **{OWN_KEY_ARG[provider]: key.get_secret_value()}, **kwargs)
