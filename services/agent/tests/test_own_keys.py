"""Own keys (TECH_SPEC §11.3): held in memory only, checked before a run, and never recorded anywhere.

The key-leak test at the bottom runs an own-key run whose "provider" echoes the key in an error and whose
"SDK" logs it, then searches every table (checkpoints included), every event, every API response and the
captured logs for it. The database parts need TEST_DATABASE_URL, like tests/test_db.py.
"""
import logging
import secrets

import pytest
from pydantic import SecretStr
from sqlalchemy import select, text

from app.core import redact
from app.db.checkpoints import serializer
from app.db.models import Run, UsageDaily
from app.db.session import make_sessions, transaction
from app.llm.key_check import KeyRejected, classify
from app.llm.models import own_model
from app.repositories.runs import create_run
from app.runner.contexts import live_context
from app.runner.keys import KeyVault, OwnKey
from tests.test_api import ME, OBJECTIVE, api, parse_sse, wait_status
from tests.test_db import engine, needs_db  # noqa: F401  (engine is a fixture)
from tests.test_persist import full_context


def new_key() -> str:
    return "own-" + secrets.token_hex(16)           # no known key shape: only exact redaction can catch it


def headers(key: str, provider: str = "anthropic", tavily: str | None = None) -> dict:
    h = {**ME, "X-Provider": provider, "X-Provider-Key": key}
    return {**h, "X-Tavily-Key": tavily} if tavily else h


# ── Redaction and the vault (no database) ────────────────────────────────────────────────────────────────────
def test_registered_keys_and_key_shaped_strings_are_redacted():
    key = new_key()
    redact.register(key)
    try:
        text_ = f"401 for {key}; also AIza{'x' * 35} and sk-ant-{'y' * 20} and tvly-{'z' * 20}"
        cleaned = redact.redact(text_)
        assert key not in cleaned and "AIza" not in cleaned and "sk-ant" not in cleaned and "tvly-" not in cleaned
        assert redact.error_text(RuntimeError(f"bad key {key}")) == "RuntimeError: bad key [redacted]"
        assert redact.redact_obj({"a": [f"x {key}"], "n": 3}) == {"a": ["x [redacted]"], "n": 3}
    finally:
        redact.unregister(key)


def test_log_lines_and_tracebacks_are_redacted(caplog):
    redact.install_log_redaction()
    key = new_key()
    redact.register(key)
    try:
        logging.getLogger("some.sdk.deep.inside").warning("calling with key=%s", key)
        try:
            raise ValueError(f"invalid api key {key}")
        except ValueError:
            logging.getLogger("app").exception("failed")
        assert "calling with key=[redacted]" in caplog.text
        assert key not in caplog.text and "invalid api key [redacted]" in caplog.text
    finally:
        redact.unregister(key)


def test_the_vault_forgets_keys_and_only_the_key_it_was_given():
    vault, key, run_id = KeyVault(), new_key(), __import__("uuid").uuid4()
    first = OwnKey.build("groq", key)
    assert key not in repr(first) and first.models() == {"provider": "groq", "strong": "openai/gpt-oss-120b",
                                                         "cheap": "openai/gpt-oss-20b", "own_search": False}
    vault.put(run_id, first)
    assert redact.redact(key) == "[redacted]"
    second = OwnKey.build("groq", key)                  # the user resent it (approving a plan)
    vault.put(run_id, second)
    vault.drop(run_id, first)                           # the old run task finishing must not remove the new key
    assert vault.get(run_id) is second
    vault.drop(run_id, second)
    assert len(vault) == 0 and redact.redact(key) == key   # no longer registered


@pytest.mark.parametrize("error, reason", [("401 Unauthorized", "key_rejected"),
                                           ("404 model not found", "model_unavailable"),
                                           ("429 RESOURCE_EXHAUSTED", "key_limited"), ("boom", "key_check_failed")])
def test_a_failed_key_check_says_why_without_echoing_the_provider(error, reason):
    key = new_key()
    rejected = classify(RuntimeError(f"{error} for key {key}"), OwnKey.build("openai", key))
    assert isinstance(rejected, KeyRejected) and rejected.reason == reason and key not in rejected.message


def test_own_key_models_and_context_use_the_users_key_and_no_fallback():
    key, tavily = new_key(), "tvly-" + secrets.token_hex(12)
    model = own_model("anthropic", "claude-haiku-5-5", SecretStr(key))
    assert key not in repr(model) and key not in str(model.model_dump())
    own = OwnKey.build("anthropic", key, tavily=tavily)
    run = Run(id=__import__("uuid").uuid4(), depth="deep", mode="byok")
    ctx = live_context(run, own)
    assert ctx.fallbacks == {}
    assert ctx.planner.model == "claude-sonnet-5-6" and ctx.worker.model == "claude-haiku-5-5"


def test_a_saved_exception_is_redacted_text():
    key = new_key()
    redact.register(key)
    try:
        kind, blob = serializer().dumps_typed(PermissionError(f"401: API key {key} is not valid"))
        assert key.encode() not in blob and b"[redacted]" in blob
        assert "PermissionError" in str(serializer().loads_typed((kind, blob)))
    finally:
        redact.unregister(key)


# ── Through the API (database) ───────────────────────────────────────────────────────────────────────────────
class FakeCheck:
    def __init__(self, reject: KeyRejected | None = None):
        self.seen: list[OwnKey] = []
        self.reject = reject

    async def __call__(self, own: OwnKey) -> None:
        self.seen.append(own)
        if self.reject:
            raise self.reject


@needs_db
async def test_an_own_key_run_skips_the_free_quota_and_may_go_deep(engine):  # noqa: F811
    check, key = FakeCheck(), new_key()
    async with api(check_key=check) as client:
        assert (await client.post("/api/runs", json={"objective": OBJECTIVE, "depth": "deep"},
                                  headers=ME)).status_code == 403        # deep needs an own key
        created = await client.post("/api/runs", json={"objective": OBJECTIVE, "depth": "deep",
                                                       "cheap_model": "claude-haiku-5-5"}, headers=headers(key))
        assert created.status_code == 202 and len(check.seen) == 1
        run_id = created.json()["run_id"]
        detail = await wait_status(client, run_id, {"completed", "failed"})
        assert detail["status"] == "completed" and detail["mode"] == "byok"
        assert detail["models"] == {"provider": "anthropic", "strong": "claude-sonnet-5-6",
                                    "cheap": "claude-haiku-5-5", "own_search": False}
        async with client.app.state.sessions() as s:
            assert (await s.scalars(select(UsageDaily))).all() == []      # no free run taken
        assert len(client.app.state.keys) == 0                            # forgotten when the run ended


@needs_db
async def test_a_rejected_key_creates_no_run(engine):  # noqa: F811
    check = FakeCheck(KeyRejected("key_rejected", "Anthropic rejected this key."))
    async with api(check_key=check) as client:
        response = await client.post("/api/runs", json={"objective": OBJECTIVE}, headers=headers(new_key()))
        assert response.status_code == 400 and response.json()["detail"]["reason"] == "key_rejected"
        bad = await client.post("/api/runs", json={"objective": OBJECTIVE}, headers=headers(new_key(), "acme"))
        assert bad.status_code == 422
        assert (await client.get("/api/runs", headers=ME)).json()["runs"] == []


@needs_db
async def test_a_run_whose_key_was_lost_in_a_restart_resumes_with_the_key(engine):  # noqa: F811
    key = new_key()
    async with api(check_key=FakeCheck()) as client:
        async with transaction(client.app.state.sessions) as s:            # as if created before a restart
            run = await create_run(s, "user_1", OBJECTIVE, "quick", mode="byok",
                                   models=OwnKey.build("groq", key).models())
        client.app.state.runner.wake()
        failed = await wait_status(client, run.id, {"failed", "completed"})
        assert failed["status"] == "failed"
        url = f"/api/runs/{run.id}/resume"
        assert (await client.post(url, headers=ME)).status_code == 400             # no key
        assert (await client.post(url, headers=headers(key, "openai"))).status_code == 422   # other provider
        assert (await client.post(url, headers=headers(key, "groq"))).status_code == 202
        done = await wait_status(client, run.id, {"completed", "failed"})
        assert done["status"] == "completed"
        assert (await client.post(url, headers=headers(key, "groq"))).status_code == 409    # nothing to resume


@needs_db
async def test_approving_an_own_key_plan_needs_the_key_again(engine):  # noqa: F811
    key = new_key()
    async with api(check_key=FakeCheck()) as client:
        run_id = (await client.post("/api/runs", json={"objective": OBJECTIVE, "review_plan": True},
                                    headers=headers(key))).json()["run_id"]
        await wait_status(client, run_id, {"awaiting_review"})
        assert len(client.app.state.keys) == 0                  # paused: the key is already forgotten
        plan = f"/api/runs/{run_id}/plan"
        missing = await client.post(plan, json={"approve": True}, headers=ME)
        assert missing.status_code == 400 and missing.json()["detail"]["reason"] == "key_required"
        assert (await client.post(plan, json={"approve": True}, headers=headers(key))).status_code == 202
        assert (await wait_status(client, run_id, {"completed", "failed"}))["status"] == "completed"


# ── The key-leak test ────────────────────────────────────────────────────────────────────────────────────────
def leaky_context(run, own):
    """A provider that echoes the key in an error, and an SDK that logs it: the worst realistic case."""
    ctx = full_context()
    secret = own.key.get_secret_value()
    ctx.worker.fail = {"q2": f"401 Unauthorized: API key {secret} is not valid"}
    logging.getLogger("provider.sdk").warning("POST /v1/messages x-api-key=%s", secret)
    return ctx


async def everything_in_the_database(engine) -> str:  # noqa: F811
    """Every row of every table, Scout's and LangGraph's checkpoint tables, as text (bytea shows as hex)."""
    dump = []
    async with make_sessions(engine)() as s:
        tables = (await s.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'"))).scalars()
        for table in list(tables):
            rows = (await s.execute(text(f'SELECT t::text FROM "{table}" t'))).scalars().all()
            dump.append(f"{table}: " + "\n".join(rows))
    return "\n".join(dump)


@needs_db
async def test_an_own_key_never_reaches_the_database_events_responses_or_logs(engine, caplog):  # noqa: F811
    caplog.set_level(logging.DEBUG)
    key, tavily = new_key(), "search-" + secrets.token_hex(16)
    async with api(make_context=leaky_context, check_key=FakeCheck()) as client:
        run_id = (await client.post("/api/runs", json={"objective": OBJECTIVE, "review_plan": True},
                                    headers=headers(key, tavily=tavily))).json()["run_id"]
        await wait_status(client, run_id, {"awaiting_review"})
        await client.post(f"/api/runs/{run_id}/plan", json={"approve": True}, headers=headers(key, tavily=tavily))
        detail = await wait_status(client, run_id, {"completed", "failed"})
        assert detail["status"] == "completed"
        responses = [(await client.get(f"/api/runs/{run_id}{path}", headers=ME)).text
                     for path in ("", "/events", "/sources", "/evidence", "/report")]
        responses.append((await client.get("/api/runs", headers=ME)).text)
        events = parse_sse(responses[1])
        assert any("[redacted]" in str(e["payload"]) for e in events)   # the echoed key was there, and was caught
        assert len(client.app.state.keys) == 0
    database = await everything_in_the_database(engine)
    assert "checkpoint_blobs" in database and "run_events" in database
    for secret in (key, tavily):
        hex_ = secret.encode().hex()
        assert secret not in database and hex_ not in database, "key in the database"
        assert all(secret not in r for r in responses), "key in an API response"
        assert secret not in caplog.text, "key in the logs"
    assert "x-api-key=[redacted]" in caplog.text                          # the SDK's log line was redacted
