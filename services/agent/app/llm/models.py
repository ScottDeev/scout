"""Chat models per role, built with LangChain's init_chat_model (ADR 005)."""
from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel

from app.core.config import Settings, get_settings
from app.llm.policy import FREE_MODELS, Role

TIMEOUT_SECONDS = 300         # B0 answers took 27-65 s; the largest prompt passed 120 s
MAX_RETRIES = 1               # rate limits are handled by our callers, not by silent library retries


class MissingKey(RuntimeError):
    pass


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
    else:
        raise ValueError(f"no key mapping for provider {provider}")
    if key is None:
        raise MissingKey(f"{role} needs a key for {provider} in services/agent/.env")
    return init_chat_model(model_id, timeout=TIMEOUT_SECONDS, max_retries=MAX_RETRIES,
                           **{key_arg: key.get_secret_value()})


def model_id(role: Role) -> str:
    return FREE_MODELS[role]
