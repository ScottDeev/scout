"""Apply Alembic migrations, safely even when two processes start at once (TECH_SPEC §7).

    uv run -m app.db.migrate              # upgrade to the latest revision
    uv run -m app.db.migrate --check      # exit 1 if the database is behind

At startup, the API calls migrate(). It also creates LangGraph's checkpoint tables (LangGraph manages those
itself). A Postgres advisory lock makes a second instance wait until the first has
finished, instead of both trying to create the same tables.
"""
import argparse
import asyncio
import sys
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncEngine

from app.db.checkpoints import setup_checkpoints
from app.db.session import make_engine

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"
LOCK_ID = 727_268_001          # any constant; only Scout's migrations take this lock


def alembic_config(connection: Connection | None = None) -> Config:
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS_DIR))
    if connection is not None:
        config.attributes["connection"] = connection   # env.py uses it instead of opening its own
    return config


def head() -> str:
    return ScriptDirectory.from_config(alembic_config()).get_current_head()


def current(connection: Connection) -> str | None:
    return MigrationContext.configure(connection).get_current_revision()


async def migrate(engine: AsyncEngine, revision: str = "head", checkpoints: bool = True) -> str | None:
    """Upgrade under an advisory lock: Scout's tables, then LangGraph's checkpoint tables. Returns the revision
    the database is at afterwards."""
    async with engine.connect() as conn:
        await conn.execute(text("SELECT pg_advisory_lock(:id)"), {"id": LOCK_ID})
        try:
            await conn.run_sync(lambda sync: command.upgrade(alembic_config(sync), revision))
            await conn.commit()
            if checkpoints:
                await setup_checkpoints(engine.url.render_as_string(hide_password=False))
            return await conn.run_sync(current)
        finally:
            await conn.execute(text("SELECT pg_advisory_unlock(:id)"), {"id": LOCK_ID})
            await conn.commit()


async def downgrade(engine: AsyncEngine, revision: str = "base") -> None:
    async with engine.connect() as conn:
        await conn.run_sync(lambda sync: command.downgrade(alembic_config(sync), revision))
        await conn.commit()


async def is_current(engine: AsyncEngine) -> bool:
    async with engine.connect() as conn:
        return await conn.run_sync(current) == head()


async def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="only report whether the database is up to date")
    args = parser.parse_args(argv)
    engine = make_engine()
    try:
        if args.check:
            ok = await is_current(engine)
            print("up to date" if ok else f"behind: latest is {head()}")
            return 0 if ok else 1
        print(f"database at {await migrate(engine)}")
        return 0
    finally:
        await engine.dispose()


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1:])))
