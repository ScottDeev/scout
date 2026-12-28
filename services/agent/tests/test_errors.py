"""Which provider errors are retried: overloads and dropped connections yes, rate limits never."""
import httpx

from app.llm.errors import is_rate_limit, is_transient


def test_overloads_and_dropped_connections_are_transient():
    assert is_transient(RuntimeError("503 UNAVAILABLE high demand"))
    assert is_transient(httpx.ReadError(""))                      # empty message: the type name is enough
    assert is_transient(httpx.ConnectError("connection refused"))


def test_a_rate_limit_is_never_transient():
    error = RuntimeError("429 RESOURCE_EXHAUSTED: quota exceeded")
    assert is_rate_limit(error) and not is_transient(error)
    assert not is_transient(ValueError("bad schema"))


async def test_call_with_retries_retries_overloads_then_succeeds():
    from app.llm.errors import call_with_retries
    attempts, waits = [], []

    async def flaky():
        attempts.append(1)
        if len(attempts) < 3:
            raise RuntimeError("503 UNAVAILABLE")
        return "ok"

    async def no_wait(seconds):
        waits.append(seconds)

    assert await call_with_retries(flaky, sleep=no_wait) == "ok"
    assert waits == [10.0, 30.0]


async def test_call_with_retries_never_retries_a_rate_limit():
    import pytest

    from app.llm.errors import call_with_retries
    attempts = []

    async def limited():
        attempts.append(1)
        raise RuntimeError("429 RESOURCE_EXHAUSTED")

    with pytest.raises(RuntimeError, match="429"):
        await call_with_retries(limited, sleep=None)
    assert len(attempts) == 1
