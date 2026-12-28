"""Classifying and retrying provider errors, shared by the agent and the eval runners.

- rate limit (429, quota): stop. Retrying spends more of the daily quota and fails again.
- overload (503, timeouts): transient. Wait and retry.
"""
import asyncio

RATE_LIMIT_SIGNS = ("429", "resource_exhausted", "resourceexhausted", "rate limit", "ratelimit", "quota")
OVERLOAD_SIGNS = ("503", "unavailable", "overloaded", "high demand", "500 internal", "deadline", "timeout",
                  "timed out",
                  # dropped connections (httpx), seen as "ReadError" in EXPERIMENTS 004
                  "readerror", "connecterror", "remoteprotocolerror", "connection reset")


def error_text(error: BaseException) -> str:
    return f"{type(error).__name__} {error}".lower()


def is_rate_limit(error: BaseException) -> bool:
    return any(sign in error_text(error) for sign in RATE_LIMIT_SIGNS)


def is_overload(error: BaseException) -> bool:
    return any(sign in error_text(error) for sign in OVERLOAD_SIGNS)


def is_transient(error: BaseException) -> bool:
    """Worth retrying: an overload that isn't also a rate limit."""
    return is_overload(error) and not is_rate_limit(error)


async def call_with_retries(call, *, retries: int = 3, delay: float = 10.0, factor: float = 3.0,
                            max_delay: float = 90.0, sleep=None):
    """Run `await call()`, retrying transient provider errors (10 s, 30 s, 90 s by default).

    For single model calls outside an agent (planner, coverage check); agents use ModelRetryMiddleware.
    A rate limit or any other error is raised at once.
    """
    sleep = sleep or asyncio.sleep
    for attempt in range(retries + 1):
        try:
            return await call()
        except Exception as error:
            if attempt == retries or not is_transient(error):
                raise
            await sleep(min(delay * factor ** attempt, max_delay))

