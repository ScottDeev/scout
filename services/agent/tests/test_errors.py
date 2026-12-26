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
