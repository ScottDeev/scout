"""Classifying provider errors, shared by the agent and the eval runners.

- rate limit (429, quota): stop. Retrying spends more of the daily quota and fails again.
- overload (503, timeouts): transient. Wait and retry.
"""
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
