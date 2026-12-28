"""Fallback models, with a circuit breaker (TECH_SPEC §5.2). Which model backs up which role: policy.py.

When a model is rate limited, or still overloaded after its retries, the call goes to the fallback model.
The breaker then stays open for that model for `COOLDOWN` seconds: every call in the run goes straight to
the fallback instead of waiting through the same retries again. After the cooldown the primary is tried
again (if it fails, the breaker reopens).

Why not LangChain's ModelFallbackMiddleware: it tries the primary first on every model call in the agent
loop, so an agent making 6 calls during an outage would wait through 6 rounds of retries (about 13 minutes
at 10 s, 30 s and 90 s). Tested in tests/test_events_and_fallback.py.

Breakers are per model: Flash's daily limit says nothing about Flash-Lite's.
"""
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from langchain.agents.middleware import AgentMiddleware, ModelRequest
from langchain_core.language_models import BaseChatModel

from app.llm.errors import call_with_retries, is_rate_limit, is_transient
from app.llm.usage import model_name

COOLDOWN = 120.0              # seconds a failed model is skipped before it's tried again


def should_fall_back(error: BaseException) -> bool:
    """Switch provider when the primary is rate limited or still unavailable after its retries."""
    return is_rate_limit(error) or is_transient(error)


@dataclass
class Breakers:
    """One breaker per model name, shared by everything in a run."""
    cooldown: float = COOLDOWN
    clock: Callable[[], float] = time.monotonic
    _open_until: dict[str, float] = field(default_factory=dict)

    def is_open(self, model: Any) -> bool:
        return self.clock() < self._open_until.get(model_name(model) or "", 0.0)

    def trip(self, model: Any) -> None:
        self._open_until[model_name(model) or ""] = self.clock() + self.cooldown


async def call_with_fallback(call: Callable[[Any], Awaitable[Any]], primary: Any, fallback: Any = None, *,
                             breakers: Breakers | None = None, delay: float = 10.0, sleep=None) -> Any:
    """`await call(model)` on the primary with retries; on a rate limit or a lasting outage, the same call
    on the fallback (also with retries). For single calls: planner, coverage check, writer, forced answer."""
    breakers = breakers or Breakers()
    if fallback is None or not breakers.is_open(primary):
        try:
            return await call_with_retries(lambda: call(primary), delay=delay, sleep=sleep)
        except Exception as error:
            if fallback is None or not should_fall_back(error):
                raise
            breakers.trip(primary)
    return await call_with_retries(lambda: call(fallback), delay=delay, sleep=sleep)


class FallbackMiddleware(AgentMiddleware):
    """For question agents. Listed before ModelRetryMiddleware, so it wraps the retries: the primary is
    retried first, then the fallback gets its own retries."""

    def __init__(self, fallback: BaseChatModel, breakers: Breakers):
        super().__init__()
        self.fallback, self.breakers = fallback, breakers

    async def awrap_model_call(self, request: ModelRequest, handler: Callable[[ModelRequest], Awaitable[Any]]):
        if self.breakers.is_open(request.model):
            return await handler(request.override(model=self.fallback))
        try:
            return await handler(request)
        except Exception as error:
            if not should_fall_back(error):
                raise
            self.breakers.trip(request.model)
        return await handler(request.override(model=self.fallback))
