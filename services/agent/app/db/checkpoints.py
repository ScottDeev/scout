"""LangGraph checkpoints in Postgres (TECH_SPEC §8): the graph's state saved after every step, so a run that
dies mid-way resumes from its last finished step. thread_id = run id.

Two deliberate differences from LangGraph's own helper, AsyncPostgresSaver.from_conn_string:
- prepare_threshold=None. The helper sets 0 (prepare every statement), which breaks behind Neon's PgBouncer
  pooler in transaction mode: a prepared statement lives on one server connection, the next query may get another.
- An allow-list for loading. By default LangGraph will import and call any class named in a checkpoint,
  with a warning. Checkpoints only ever hold Scout's own state types, so only those (plus LangGraph's safe
  defaults) may be rebuilt. Anything else loads as plain data instead of running code.
"""
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from psycopg import AsyncConnection
from psycopg.rows import dict_row
from sqlalchemy.engine import make_url

from app.agent.assess import Assessment, AssessResult, Conflict, ConflictClaim, FollowUp, QuestionCoverage
from app.agent.plan import ResearchQuestion
from app.agent.report import Issue, Quality
from app.core.redact import error_text
from app.graph.state import WorkerRun

STATE_TYPES = (ResearchQuestion, WorkerRun, FollowUp, Conflict, AssessResult, Assessment, QuestionCoverage,
               ConflictClaim, Quality, Issue)
ALLOWED = [(t.__module__, t.__name__) for t in STATE_TYPES] + [("langgraph.types", "Send")]


LANGGRAPH_TABLES = ("checkpoints", "checkpoint_blobs", "checkpoint_writes", "checkpoint_migrations")


def ours(name, type_, parent_names) -> bool:
    """Alembic's filter. LangGraph creates and migrates its checkpoint tables itself; without this, autogenerate
    sees tables that aren't in our models and writes a migration that drops them."""
    if type_ == "table":
        return name not in LANGGRAPH_TABLES
    if type_ == "index":
        return parent_names.get("table_name") not in LANGGRAPH_TABLES
    return True


class RedactingSerializer(JsonPlusSerializer):
    """LangGraph saves a failed step's exception (an `__error__` write). Save it as redacted text instead: a
    provider error can contain the key it was called with (TECH_SPEC §11.3)."""

    def dumps_typed(self, obj: Any) -> tuple[str, bytes]:
        if isinstance(obj, BaseException):
            obj = RuntimeError(error_text(obj, 1000))
        return super().dumps_typed(obj)


def serializer() -> JsonPlusSerializer:
    return RedactingSerializer(allowed_msgpack_modules=ALLOWED)


def libpq_url(url: str) -> str:
    """psycopg wants a plain postgresql:// URL, without SQLAlchemy's +driver suffix."""
    return make_url(url).set(drivername="postgresql").render_as_string(hide_password=False)


@asynccontextmanager
async def open_checkpointer(url: str) -> AsyncIterator[AsyncPostgresSaver]:
    """One connection for the length of a run, closed afterwards (so Neon can sleep between runs)."""
    async with await AsyncConnection.connect(libpq_url(url), autocommit=True, prepare_threshold=None,
                                             row_factory=dict_row) as conn:
        yield AsyncPostgresSaver(conn, serde=serializer())


async def setup_checkpoints(url: str) -> None:
    """Create or upgrade LangGraph's checkpoint tables (it keeps its own migration record)."""
    async with open_checkpointer(url) as saver:
        await saver.setup()
