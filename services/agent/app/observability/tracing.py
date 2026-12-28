"""Langfuse tracing for model calls (TECH_SPEC §13).

Every LangChain call made with `tracing_config(...)` becomes a Langfuse trace with its prompt,
output, tokens and latency. Without Langfuse keys, tracing is off and calls run unchanged.

Traces must never hold a key (TECH_SPEC §11.3). Keys are never put in prompts or metadata, and as a
second line of defence `redact` masks any configured secret before data leaves the process.
"""
from functools import lru_cache
from typing import Any

from langfuse import Langfuse
from langfuse.langchain import CallbackHandler

from app.core.config import Settings, get_settings

REDACTED = "[redacted]"


def secret_values(settings: Settings) -> list[str]:
    secrets = [settings.gemini_api_key, settings.mistral_api_key, settings.groq_api_key, settings.tavily_api_key,
               settings.langfuse_secret_key]
    return [s.get_secret_value() for s in secrets if s is not None and len(s.get_secret_value()) >= 8]


def redact(data: Any, secrets: list[str]) -> Any:
    """Replace any secret inside strings, lists and dicts, however deeply nested."""
    if isinstance(data, str):
        for secret in secrets:
            data = data.replace(secret, REDACTED)
        return data
    if isinstance(data, dict):
        return {key: redact(value, secrets) for key, value in data.items()}
    if isinstance(data, list | tuple):
        return type(data)(redact(item, secrets) for item in data)
    return data


@lru_cache
def langfuse_client() -> Langfuse | None:
    settings = get_settings()
    if not (settings.langfuse_public_key and settings.langfuse_secret_key):
        return None
    secrets = secret_values(settings)
    return Langfuse(
        public_key=settings.langfuse_public_key,
        secret_key=settings.langfuse_secret_key.get_secret_value(),
        host=settings.langfuse_host,
        environment=settings.environment,
        mask=lambda *, data, **_: redact(data, secrets),
    )


def tracing_config(name: str, *, session_id: str | None = None, tags: list[str] | None = None,
                   metadata: dict[str, Any] | None = None) -> dict[str, Any]:
    """A LangChain RunnableConfig that traces the call to Langfuse; {} when tracing is off."""
    client = langfuse_client()
    if client is None:
        return {}
    trace_metadata: dict[str, Any] = {"langfuse_trace_name": name, **(metadata or {})}
    if session_id:
        trace_metadata["langfuse_session_id"] = session_id
    if tags:
        trace_metadata["langfuse_tags"] = tags
    return {"callbacks": [CallbackHandler(public_key=get_settings().langfuse_public_key)],
            "metadata": trace_metadata, "run_name": name}


def flush() -> None:
    """Send buffered traces before a short-lived script exits."""
    client = langfuse_client()
    if client is not None:
        client.flush()
