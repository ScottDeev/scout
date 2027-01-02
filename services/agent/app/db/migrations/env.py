"""Alembic environment. Migrations run on a connection migrate() passes in, or (for the alembic CLI, e.g.
`uv run alembic revision --autogenerate -m "..."`) on one opened from DATABASE_URL."""
import asyncio

from alembic import context
from sqlalchemy.engine import Connection

from app.db.checkpoints import ours
from app.db.models import Base

target_metadata = Base.metadata
def run(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata, compare_type=True,
                      include_name=ours)
    with context.begin_transaction():
        context.run_migrations()


async def run_from_settings() -> None:
    from app.db.session import make_engine

    engine = make_engine()
    try:
        async with engine.connect() as conn:
            await conn.run_sync(run)
            await conn.commit()
    finally:
        await engine.dispose()


if context.is_offline_mode():
    raise SystemExit("offline (--sql) migrations aren't supported: run them against a database")
connection = context.config.attributes.get("connection")
if connection is not None:
    run(connection)
else:
    asyncio.run(run_from_settings())
