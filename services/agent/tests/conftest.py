import pytest

from app.observability import tracing


@pytest.fixture(autouse=True)
def no_real_tracing(monkeypatch):
    """Tests never send traces, even when .env holds real Langfuse keys."""
    monkeypatch.setattr(tracing, "langfuse_client", lambda: None)
