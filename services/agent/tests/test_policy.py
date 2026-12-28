from app.llm.policy import FALLBACK_MODELS, FREE_LIMITS, FREE_MODELS, min_interval


def test_every_free_and_fallback_model_has_recorded_limits():
    assert set(FREE_MODELS.values()) | set(FALLBACK_MODELS.values()) <= set(FREE_LIMITS)


def test_no_role_falls_back_to_its_own_model():
    assert all(FREE_MODELS[role] != model for role, model in FALLBACK_MODELS.items())


def test_interval_respects_the_tighter_of_the_request_and_token_limits():
    assert min_interval("google_genai:gemini-3.6-flash", 15_000) == 15.0      # 5 rpm binds: 12 s x 1.25
    assert min_interval("groq:openai/gpt-oss-120b", 6_000) == 56.2            # 8k tpm binds: 45 s x 1.25
    assert min_interval("unknown:model", 15_000) is None
