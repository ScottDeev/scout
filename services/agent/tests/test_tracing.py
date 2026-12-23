from langfuse import Langfuse
from pydantic import SecretStr

from app.core.config import Settings
from app.observability import tracing


def test_redact_masks_secrets_anywhere_in_nested_data():
    data = {"messages": [("human", "key=AIzaSECRET123 here")], "meta": {"k": "AIzaSECRET123"}, "n": 3}
    out = tracing.redact(data, ["AIzaSECRET123"])
    assert "AIzaSECRET123" not in str(out) and out["n"] == 3 and isinstance(out["messages"][0], tuple)


def test_secret_values_lists_configured_keys_only():
    settings = Settings(_env_file=None, gemini_api_key=SecretStr("gemini-secret-1"))
    assert tracing.secret_values(settings) == ["gemini-secret-1"]


def test_tracing_is_off_without_a_client():
    assert tracing.tracing_config("x", session_id="s") == {}


def test_tracing_config_names_the_trace_and_sets_session_and_tags(monkeypatch):
    client = Langfuse(public_key="pk-lf-test", secret_key="sk-lf-test", tracing_enabled=False)
    monkeypatch.setattr(tracing, "langfuse_client", lambda: client)
    monkeypatch.setattr(tracing, "get_settings", lambda: Settings(_env_file=None, langfuse_public_key="pk-lf-test"))
    config = tracing.tracing_config("eval-b0", session_id="2026-12-22-b0", tags=["eval"], metadata={"topic_id": "t"})
    assert config["run_name"] == "eval-b0" and len(config["callbacks"]) == 1
    assert config["metadata"] == {"langfuse_trace_name": "eval-b0", "topic_id": "t",
                                  "langfuse_session_id": "2026-12-22-b0", "langfuse_tags": ["eval"]}
