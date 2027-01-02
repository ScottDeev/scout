"""Postgres tables (TECH_SPEC §7). SQLAlchemy 2 typed models; Alembic migrations are generated from these.

Design choices worth knowing:
- Text with CHECK constraints instead of Postgres ENUM types: adding a status later is a one-line migration,
  not an ALTER TYPE dance.
- Questions and evidence keep the agent's own ids ("q2", "q2-e3") as keys, scoped to the run. Parallel agents
  make those ids without coordinating, and events, citations and the UI already use them, so no lookup table.
- `runs` is also the job queue (TECH_SPEC §8): status, lease_until and attempts live on the row.
- Page text sits in its own table, so listing a run's sources never loads megabytes of text.
- Every child table cascades from `runs`: deleting a run deletes everything it produced.
"""
from datetime import date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    MetaData,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy import text as sql
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Stable constraint names, so migrations can refer to them (and drop them) by name.
NAMING = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

RUN_STATUSES = ("queued", "planning", "awaiting_review", "researching", "assessing", "writing", "verifying",
                "completed", "failed", "cancelled")                                   # PRD §5
TERMINAL_STATUSES = ("completed", "failed", "cancelled")
DEPTHS = ("quick", "standard", "deep")
MODES = ("free", "byok")
QUESTION_STATUSES = ("pending", "researching", "done", "insufficient")              # app/agent/plan.py
SOURCE_STATUSES = ("ok", "failed", "blocked")                                         # app/models/sources.py
EVIDENCE_VERDICTS = ("verified", "quote_not_found", "page_not_read")                 # app/agent/evidence.py


def one_of(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)


def created() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(Text, primary_key=True)                # Clerk user id
    created_at: Mapped[datetime] = created()


class Run(Base):
    __tablename__ = "runs"
    __table_args__ = (
        CheckConstraint(one_of("status", RUN_STATUSES), name="status"),
        CheckConstraint(one_of("depth", DEPTHS), name="depth"),
        CheckConstraint(one_of("mode", MODES), name="mode"),
        Index("ix_runs_owner_id_created_at", "owner_id", sql("created_at DESC")),
        # The runner's claim query only ever looks at unfinished runs, oldest first.
        Index("ix_runs_open", "created_at", postgresql_where=sql(f"NOT ({one_of('status', TERMINAL_STATUSES)})")),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=sql("gen_random_uuid()"))
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    objective: Mapped[str] = mapped_column(Text, nullable=False)
    instructions: Mapped[str | None] = mapped_column(Text)
    depth: Mapped[str] = mapped_column(Text, nullable=False)
    mode: Mapped[str] = mapped_column(Text, nullable=False, server_default="free")
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="queued")
    stage: Mapped[str | None] = mapped_column(Text)                        # the graph node running now
    plan: Mapped[dict[str, Any] | None] = mapped_column(JSONB)          # the model's plan and code's notes
    review_decision: Mapped[dict[str, Any] | None] = mapped_column(JSONB)   # what the user approved or edited
    models: Mapped[dict[str, Any] | None] = mapped_column(JSONB)   # own-key runs: provider and models, never the key
    review_plan: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=sql("false"))
    limits: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)  # the depth limits, frozen at creation
    usage: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default=sql("'{}'::jsonb"))
    error: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    cancel_requested: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=sql("false"))
    langfuse_trace_id: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created()
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Question(Base):
    __tablename__ = "questions"
    __table_args__ = (CheckConstraint(one_of("status", QUESTION_STATUSES), name="status"),)
    run_id: Mapped[UUID] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), primary_key=True)
    id: Mapped[str] = mapped_column(Text, primary_key=True)                # "q1"
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    rationale: Mapped[str | None] = mapped_column(Text)                    # the plan's "why"
    queries: Mapped[list[str]] = mapped_column(JSONB, nullable=False, server_default=sql("'[]'::jsonb"))
    expected_evidence: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="pending")
    round_added: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")


class Source(Base):
    __tablename__ = "sources"
    __table_args__ = (
        CheckConstraint(one_of("status", SOURCE_STATUSES), name="status"),
        UniqueConstraint("run_id", "canonical_url"),                       # one row per page per run
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=sql("gen_random_uuid()"))
    run_id: Mapped[UUID] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), nullable=False)
    question_id: Mapped[str | None] = mapped_column(Text)                  # the question that first read it
    url: Mapped[str] = mapped_column(Text, nullable=False)
    canonical_url: Mapped[str] = mapped_column(Text, nullable=False)
    domain: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str | None] = mapped_column(Text)
    published_at: Mapped[str | None] = mapped_column(Text)                 # as the page gives it: often not a date
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    failure_reason: Mapped[str | None] = mapped_column(Text)
    fetched_via: Mapped[str | None] = mapped_column(Text)
    content_hash: Mapped[str | None] = mapped_column(Text)
    char_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")


class SourceText(Base):
    __tablename__ = "source_texts"
    source_id: Mapped[UUID] = mapped_column(ForeignKey("sources.id", ondelete="CASCADE"), primary_key=True)
    text: Mapped[str] = mapped_column(Text, nullable=False)


class EvidenceRow(Base):
    __tablename__ = "evidence"
    __table_args__ = (
        CheckConstraint(one_of("verdict", EVIDENCE_VERDICTS), name="verdict"),
        ForeignKeyConstraint(["run_id", "question_id"], ["questions.run_id", "questions.id"], ondelete="CASCADE"),
    )
    run_id: Mapped[UUID] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), primary_key=True)
    id: Mapped[str] = mapped_column(Text, primary_key=True)                # "q2-e3"
    question_id: Mapped[str] = mapped_column(Text, nullable=False)
    round: Mapped[int] = mapped_column(Integer, nullable=False)
    claim: Mapped[str] = mapped_column(Text, nullable=False)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    quote: Mapped[str] = mapped_column(Text, nullable=False)              # exactly as the model gave it
    verdict: Mapped[str] = mapped_column(Text, nullable=False)            # decided by code (quotes.py)
    match: Mapped[str | None] = mapped_column(Text)
    score: Mapped[float | None] = mapped_column(Float)
    created_at: Mapped[datetime] = created()


class ConflictRow(Base):
    __tablename__ = "conflicts"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    run_id: Mapped[UUID] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), nullable=False, index=True)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_ids: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False)


class ReportRow(Base):
    """Written in two steps, so a crash between them can resume: `write` saves the draft, `verify` the rest."""
    __tablename__ = "reports"
    run_id: Mapped[UUID] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), primary_key=True)
    draft: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)  # the writer's text, exactly as written
    markdown: Mapped[str | None] = mapped_column(Text)                     # set by verify
    citations: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)
    quality: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = created()


class RunEventRow(Base):
    __tablename__ = "run_events"
    run_id: Mapped[UUID] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), primary_key=True)
    seq: Mapped[int] = mapped_column(BigInteger, primary_key=True)       # per run, from the in-process EventLog
    type: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = created()


class UsageDaily(Base):
    """Run quotas (TECH_SPEC §11.2): one row per user per day, plus a global row with user_id NULL."""
    __tablename__ = "usage_daily"
    __table_args__ = (UniqueConstraint("day", "user_id", postgresql_nulls_not_distinct=True),)
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    day: Mapped[date] = mapped_column(Date, nullable=False)
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    runs: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    model_requests: Mapped[dict[str, int]] = mapped_column(JSONB, nullable=False,
                                                           server_default=sql("'{}'::jsonb"))


class UsageMonthly(Base):
    """Search credits (TECH_SPEC §6.3). `month` is the first day of the month."""
    __tablename__ = "usage_monthly"
    month: Mapped[date] = mapped_column(Date, primary_key=True)
    search_credits: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
