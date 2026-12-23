from app.llm.policy import FREE_LIMITS, FREE_MODELS, min_interval


def test_every_free_model_has_recorded_limits():
    assert set(FREE_MODELS.values()) <= set(FREE_LIMITS)


def test_interval_respects_the_tighter_of_the_request_and_token_limits():
    assert min_interval("google_genai:gemini-3.6-flash", 15_000) == 15.0      # 5 rpm binds: 12 s x 1.25
    assert min_interval("mistralai:mistral-small-2603", 15_000) == 56.2       # 20k tpm binds: 45 s x 1.25
    assert min_interval("unknown:model", 15_000) is None
