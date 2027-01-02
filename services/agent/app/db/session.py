"""Database engine and sessions (SQLAlchemy 2 async on psycopg 3).

- NullPool: every unit of work opens a connection and closes it. Neon's free tier sleeps when no connection is
  open, and a pool would keep idle connections (and the bill for compute hours) alive. Neon's own pooler
  (PgBouncer) makes opening a connection cheap, so a client-side pool buys little here.
- prepare_threshold=None: psycopg prepares statements it sees often, which breaks behind PgBouncer in
  transaction mode (a prepared statement lives on one server connection, the next query may get another).
"""
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings


def async_url(url: str) -> str:
    """Accept the plain postgres:// URLs Neon and docker give out; SQLAlchemy needs the driver named."""
    parsed = make_url(url)
    if parsed.drivername in ("postgres", "postgresql", "postgresql+psycopg2"):
        parsed = parsed.set(drivername="postgresql+psycopg")
    return parsed.render_as_string(hide_password=False)


def make_engine(url: str | None = None) -> AsyncEngine:
    if url is None:
        secret = get_settings().database_url
        url = secret.get_secret_value() if secret else ""
        if not url:
            raise RuntimeError("DATABASE_URL is not set: see services/agent/.env.example")
    return create_async_engine(async_url(url), poolclass=NullPool, connect_args={"prepare_threshold": None})


def make_sessions(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


@asynccontextmanager
async def transaction(sessions: async_sessionmaker[AsyncSession]) -> AsyncIterator[AsyncSession]:
    """One transaction: committed if the block finishes, rolled back if it raises."""
    async with sessions() as session, session.begin():
        yield session
