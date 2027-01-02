"""Database tests: migrations and the constraints that protect the data (TECH_SPEC §7).

They need a real Postgres, so they run only when TEST_DATABASE_URL is set, in the environment or in .env
(docker compose locally, a service container in CI). The database it points to is wiped: never point it at real data.
"""
import asyncio
import os
from datetime import UTC, date, datetime

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from app.core.config import get_settings
from app.db import migrate as m
from app.db.checkpoints import LANGGRAPH_TABLES, ours
from app.db.models import Base
from app.db.session import async_url, make_engine, make_sessions, transaction

_from_env = get_settings().test_database_url
URL = os.environ.get("TEST_DATABASE_URL") or (_from_env.get_secret_value() if _from_env else "")
needs_db = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL not set (start Postgres: docker compose up -d)")


def test_async_url_names_the_driver():
    assert async_url("postgresql://u:p@h/db?sslmode=require") == "postgresql+psycopg://u:p@h/db?sslmode=require"
    assert async_url("postgres://u:p@h/db").startswith("postgresql+psycopg://")
    assert async_url("postgresql+psycopg://u:p@h/db") == "postgresql+psycopg://u:p@h/db"


def test_empty_database_url_is_a_clear_error(monkeypatch):
    from app.db import session

    monkeypatch.setattr(session, "get_settings", lambda: type("S", (), {"database_url": None})())
    with pytest.raises(RuntimeError, match="DATABASE_URL is not set"):
        session.make_engine()


def test_migration_head_exists():
    assert m.head()


@pytest.fixture
async def engine():
    from sqlalchemy.engine import make_url

    if "test" not in (make_url(URL).database or ""):        # the fixture drops every table
        pytest.fail(f"refusing to wipe database {make_url(URL).database!r}: its name must contain 'test'")
    engine = make_engine(URL)
    async with engine.begin() as conn:                     # start every test from an empty database
        await conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    await m.migrate(engine)
    yield engine
    await engine.dispose()


async def tables(engine) -> set[str]:
    async with engine.connect() as conn:
        return set(await conn.run_sync(lambda c: inspect(c).get_table_names()))


async def add_run(session, owner="user_1", **extra):
    await session.execute(text("INSERT INTO users (id) VALUES (:id) ON CONFLICT DO NOTHING"), {"id": owner})
    row = await session.execute(text(
        "INSERT INTO runs (owner_id, objective, depth, limits) VALUES (:o, 'objective', 'quick', '{}') RETURNING id"),
        {"o": owner})
    return row.scalar_one()


@needs_db
async def test_migrations_create_every_table_and_match_the_models(engine):
    assert set(Base.metadata.tables) | set(LANGGRAPH_TABLES) <= await tables(engine)
    assert await m.is_current(engine)

    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    async with engine.connect() as conn:
        diff = await conn.run_sync(lambda c: compare_metadata(
            MigrationContext.configure(c, opts={"include_name": ours}), Base.metadata))
    assert diff == [], f"models and migrations differ: run alembic revision --autogenerate ({diff})"


@needs_db
async def test_downgrade_removes_everything_and_upgrade_restores_it(engine):
    await m.downgrade(engine)
    assert await tables(engine) <= {"alembic_version", *LANGGRAPH_TABLES}   # LangGraph's own tables stay
    await m.migrate(engine)
    assert set(Base.metadata.tables) <= await tables(engine)


@needs_db
async def test_two_instances_migrating_at_once_both_succeed(engine):
    await m.downgrade(engine)
    other = make_engine(URL)
    try:
        results = await asyncio.gather(m.migrate(engine), m.migrate(other))
    finally:
        await other.dispose()
    assert results == [m.head(), m.head()]


@needs_db
async def test_run_defaults(engine):
    sessions = make_sessions(engine)
    async with transaction(sessions) as s:
        run_id = await add_run(s)
        row = (await s.execute(text("SELECT status, mode, attempts, usage, cancel_requested FROM runs WHERE id=:id"),
                               {"id": run_id})).one()
    assert tuple(row) == ("queued", "free", 0, {}, False)


@needs_db
@pytest.mark.parametrize("column, value", [("status", "sleeping"), ("depth", "huge"), ("mode", "paid")])
async def test_run_rejects_unknown_values(engine, column, value):
    sessions = make_sessions(engine)
    with pytest.raises(IntegrityError, match=f"ck_runs_{column}"):
        async with transaction(sessions) as s:
            run_id = await add_run(s)
            await s.execute(text(f"UPDATE runs SET {column}=:v WHERE id=:id"), {"v": value, "id": run_id})


@needs_db
async def test_one_source_row_per_page_per_run(engine):
    sessions = make_sessions(engine)
    insert = text("INSERT INTO sources (run_id, url, canonical_url, domain, retrieved_at, status) "
                  "VALUES (:r, :u, 'https://a.example/x', 'a.example', now(), 'ok')")
    async with transaction(sessions) as s:
        run_id = await add_run(s)
        await s.execute(insert, {"r": run_id, "u": "https://a.example/x?utm=1"})
    with pytest.raises(IntegrityError, match="uq_sources_run_id_canonical_url"):
        async with transaction(sessions) as s:
            await s.execute(insert, {"r": run_id, "u": "https://a.example/x"})
    async with transaction(sessions) as s:                  # a different run may read the same page
        await s.execute(insert, {"r": await add_run(s), "u": "https://a.example/x"})


@needs_db
async def test_evidence_must_belong_to_a_question_of_the_same_run(engine):
    sessions = make_sessions(engine)
    async with transaction(sessions) as s:
        run_a, run_b = await add_run(s), await add_run(s)
        await s.execute(text("INSERT INTO questions (run_id, id, position, text) VALUES (:r, 'q1', 1, 'Q?')"),
                        {"r": run_a})
    evidence = text("INSERT INTO evidence (run_id, id, question_id, round, claim, source_url, quote, verdict) "
                    "VALUES (:r, 'q1-e1', 'q1', 0, 'c', 'https://a.example', 'quote', 'verified')")
    async with transaction(sessions) as s:
        await s.execute(evidence, {"r": run_a})
    with pytest.raises(IntegrityError, match="fk_evidence_run_id_question_id_questions"):
        async with transaction(sessions) as s:
            await s.execute(evidence, {"r": run_b})          # run b has no question q1


@needs_db
async def test_deleting_a_run_deletes_everything_it_produced(engine):
    sessions = make_sessions(engine)
    async with transaction(sessions) as s:
        run_id = await add_run(s)
        p = {"r": run_id}
        await s.execute(text("INSERT INTO questions (run_id, id, position, text) VALUES (:r, 'q1', 1, 'Q?')"), p)
        src = (await s.execute(text(
            "INSERT INTO sources (run_id, url, canonical_url, domain, retrieved_at, status) "
            "VALUES (:r, 'u', 'u', 'd', now(), 'ok') RETURNING id"), p)).scalar_one()
        await s.execute(text("INSERT INTO source_texts (source_id, text) VALUES (:s, 'page text')"), {"s": src})
        await s.execute(text("INSERT INTO evidence (run_id, id, question_id, round, claim, source_url, quote, "
                             "verdict) VALUES (:r, 'q1-e1', 'q1', 0, 'c', 'u', 'q', 'verified')"), p)
        await s.execute(text("INSERT INTO conflicts (run_id, summary, evidence_ids) "
                             "VALUES (:r, 's', ARRAY['q1-e1'])"), p)
        await s.execute(text("INSERT INTO reports (run_id, draft) VALUES (:r, '{\"text\": \"d\"}')"), p)
        await s.execute(text("INSERT INTO run_events (run_id, seq, type, payload) VALUES (:r, 1, 'x', '{}')"), p)
    async with transaction(sessions) as s:
        await s.execute(text("DELETE FROM runs WHERE id=:r"), p)
    async with transaction(sessions) as s:
        for table in ("questions", "sources", "source_texts", "evidence", "conflicts", "reports", "run_events"):
            assert (await s.execute(text(f"SELECT count(*) FROM {table}"))).scalar_one() == 0, table


@needs_db
async def test_event_seq_is_unique_per_run(engine):
    sessions = make_sessions(engine)
    insert = text("INSERT INTO run_events (run_id, seq, type, payload) VALUES (:r, 1, 'x', '{}')")
    async with transaction(sessions) as s:
        run_id = await add_run(s)
        await s.execute(insert, {"r": run_id})
    with pytest.raises(IntegrityError, match="pk_run_events"):
        async with transaction(sessions) as s:
            await s.execute(insert, {"r": run_id})


@needs_db
async def test_one_usage_row_per_user_per_day_including_the_global_row(engine):
    sessions = make_sessions(engine)
    insert = text("INSERT INTO usage_daily (day, user_id) VALUES (:d, :u)")
    today = date(2027, 1, 1)
    async with transaction(sessions) as s:
        await s.execute(text("INSERT INTO users (id) VALUES ('user_1')"))
        await s.execute(insert, {"d": today, "u": "user_1"})
        await s.execute(insert, {"d": today, "u": None})     # the global row
    for user in ("user_1", None):                            # NULLS NOT DISTINCT: only one global row a day
        with pytest.raises(IntegrityError, match="uq_usage_daily_day_user_id"):
            async with transaction(sessions) as s:
                await s.execute(insert, {"d": today, "u": user})


@needs_db
async def test_open_runs_index_serves_the_claim_query(engine):
    async with engine.connect() as conn:
        rows = await conn.execute(text("SELECT indexdef FROM pg_indexes WHERE indexname = 'ix_runs_open'"))
        definition = rows.scalar_one()
    assert "WHERE" in definition and "completed" in definition


def test_timestamps_are_timezone_aware():
    for table in Base.metadata.tables.values():
        for column in table.columns:
            if column.type.__class__.__name__ == "DateTime":
                assert column.type.timezone, f"{table.name}.{column.name}"
    assert datetime.now(UTC).tzinfo
