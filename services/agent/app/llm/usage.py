"""A LangChain callback that turns every model call into a `model_call` event (TECH_SPEC §5.3, §9.1).

It sits in the run's config, so it sees every call, inside agents or not: model, tokens, seconds, and
whether the call went to the fallback model. Nothing from the prompt or the reply goes into the event.
"""
import time
from typing import Any
from uuid import UUID

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.outputs import LLMResult

from app.events import EventLog


class ModelEvents(BaseCallbackHandler):
    run_inline = True                          # called in the event loop, in order, not in a thread

    def __init__(self, events: EventLog, fallback_models: set[str] | None = None):
        self.events = events
        self.fallback_models = fallback_models or set()
        self._started: dict[UUID, tuple[float, str, str]] = {}

    def on_chat_model_start(self, serialized: dict[str, Any], messages: list, *, run_id: UUID,
                            metadata: dict[str, Any] | None = None, **kwargs: Any) -> None:
        metadata = metadata or {}
        model = str(metadata.get("ls_model_name") or "unknown")
        provider = str(metadata.get("ls_provider") or "unknown")
        self._started[run_id] = (time.monotonic(), model, provider)
        if model in self.fallback_models:
            self.events.emit("model_fallback", model=model, provider=provider)

    def on_llm_end(self, response: LLMResult, *, run_id: UUID, **kwargs: Any) -> None:
        started, model, provider = self._started.pop(run_id, (time.monotonic(), "unknown", "unknown"))
        usage: dict[str, Any] = {}
        for generations in response.generations:
            for generation in generations:
                message = getattr(generation, "message", None)
                usage = dict(getattr(message, "usage_metadata", None) or {}) or usage
        self.events.emit("model_call", model=model, provider=provider, fallback=model in self.fallback_models,
                         input_tokens=usage.get("input_tokens", 0), output_tokens=usage.get("output_tokens", 0),
                         seconds=round(time.monotonic() - started, 2))

    def on_llm_error(self, error: BaseException, *, run_id: UUID, **kwargs: Any) -> None:
        started, model, provider = self._started.pop(run_id, (time.monotonic(), "unknown", "unknown"))
        self.events.emit("model_call", model=model, provider=provider, fallback=model in self.fallback_models,
                         input_tokens=0, output_tokens=0, seconds=round(time.monotonic() - started, 2),
                         error=f"{type(error).__name__}: {str(error)[:160]}")


def model_name(model: Any) -> str | None:
    """The name a chat model reports to callbacks (its `ls_model_name`)."""
    try:
        return model._get_ls_params().get("ls_model_name")
    except Exception:  # noqa: BLE001 - a model without LangSmith params just isn't marked
        return None
