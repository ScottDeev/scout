from scripts.mistral_aliases import pinned_status

MODELS = [
    {"id": "mistral-medium-2604", "aliases": ["mistral-medium-latest", "mistral-medium"]},
    {"id": "mistral-small-2506", "aliases": ["mistral-small-latest"]},
    {"id": "mistral-small-2603", "aliases": []},
]


def test_a_pinned_id_aliased_to_latest_shares_its_limits():
    assert pinned_status(MODELS, "mistral-medium-2604") == "mistral-medium-2604: same model as mistral-medium-latest"


def test_a_pinned_id_that_is_not_latest_is_flagged():
    assert "NOT the current mistral-small-latest" in pinned_status(MODELS, "mistral-small-2603")


def test_an_unlisted_id_is_reported():
    assert pinned_status(MODELS, "mistral-medium-2501") == "mistral-medium-2501: not listed for this key"
