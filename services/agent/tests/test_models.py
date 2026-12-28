import pytest
from pydantic import SecretStr

from app.core.config import Settings
from app.llm.models import MissingKey, chat_model, fallback_model
from evaluation.reports import CitedReport


def settings(**keys) -> Settings:
    return Settings(_env_file=None, **keys)


def test_writer_model_builds_with_structured_output_without_calling_anything():
    model = chat_model("writer", settings(gemini_api_key=SecretStr("test-key-not-real")))
    assert "gemini" in model.model
    model.with_structured_output(CitedReport, include_raw=True)


def test_judge_uses_groq():
    model = chat_model("judge", settings(groq_api_key=SecretStr("test-key-not-real")))
    assert model.model_name == "openai/gpt-oss-120b"


def test_small_calls_fall_back_to_groq_and_agents_to_another_gemini_model():
    keys = settings(gemini_api_key=SecretStr("k"), groq_api_key=SecretStr("k"))
    assert fallback_model("writer", keys).model_name == "openai/gpt-oss-120b"
    assert fallback_model("worker", keys).model.endswith("gemini-3.1-flash-lite")
    assert fallback_model("judge", keys) is None


def test_a_missing_fallback_key_means_no_fallback_not_a_crash():
    assert fallback_model("writer", settings(gemini_api_key=SecretStr("k"))) is None


def test_a_missing_key_fails_with_a_clear_message():
    with pytest.raises(MissingKey, match="writer needs a key for google_genai"):
        chat_model("writer", settings())


def test_a_model_override_replaces_the_role_default():
    model = chat_model("writer", settings(gemini_api_key=SecretStr("k")), model="google_genai:gemini-3.5-flash")
    assert model.model.endswith("gemini-3.5-flash")


def test_each_model_gets_one_shared_rate_limiter_from_its_limits():
    model = chat_model("worker", settings(gemini_api_key=SecretStr("k")))
    assert model.rate_limiter is not None
    assert model.rate_limiter is chat_model("worker", settings(gemini_api_key=SecretStr("k"))).rate_limiter
    assert round(model.rate_limiter.requests_per_second, 3) == round(15 / 60 / 1.25, 3)
