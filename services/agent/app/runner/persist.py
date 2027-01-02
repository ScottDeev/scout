"""Saving a run to Postgres while it runs (TECH_SPEC §7, §8).

The graph's nodes keep working on the in-memory RunStore, unchanged. This class copies what's new into the
tables **at the end of every node**, inside the node: before LangGraph saves its checkpoint for that step.
So anything a checkpoint refers to (an evidence id, the plan, the draft) is already in the database, and a
resumed run can load it back. If the database write fails, the node fails, and the step runs again on resume.

Parallel research branches finish at different times and share one store, so saving is behind a lock, and
every insert is idempotent (ON CONFLICT DO NOTHING): running a step twice never duplicates a row.
"""
import asyncio
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agent.budget import RunBudget
from app.agent.evidence import Evidence
from app.agent.plan import PlanResult, ResearchQuestion
from app.agent.report import Draft, Report
from app.core.config import DEPTH_LIMITS
from app.db.models import (
    ConflictRow,
    EvidenceRow,
    Question,
    ReportRow,
    Run,
    RunEventRow,
    Source,
    SourceText,
)
from app.db.session import transaction
from app.graph.context import ResearchContext
from app.repositories.usage import add_search_credits
from app.tools.urls import canonicalize

STATUS_FOR_NODE = {"plan": "planning", "review": "planning", "research": "researching", "assess": "assessing",
                   "write": "writing", "verify": "verifying"}


class RunPersister:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], run_id: UUID, *, counts_searches: bool = True):
        self.sessions = sessions
        self.run_id = run_id
        self.counts_searches = counts_searches        # False when the run brings its own Tavily key
        self._lock = asyncio.Lock()
        self._events = 0                      # how many of ctx.events.events are saved
        self._evidence: set[str] = set()
        self._sources: set[str] = set()       # canonical URLs
        self._plan = self._draft = self._report = False
        self._stage: str | None = None

    # ── Node boundaries (called by build.with_events) ───────────────────────────────────────────────────────
    async def node_started(self, ctx: ResearchContext, node: str) -> None:
        if node == self._stage:               # parallel research branches: one update is enough
            return
        self._stage = node
        async with transaction(self.sessions) as s:
            await s.execute(update(Run).where(Run.id == self.run_id)
                            .values(stage=node, status=STATUS_FOR_NODE.get(node, "researching")))

    async def node_finished(self, ctx: ResearchContext, node: str, update_: dict[str, Any]) -> None:
        async with self._lock, transaction(self.sessions) as s:
            if node == "plan" and ctx.store.plan is not None and not self._plan:
                await self._save_plan(s, ctx.store.plan)
            questions = update_.get("questions")
            if isinstance(questions, dict):           # the user edited the plan: it replaces the old questions
                await s.execute(delete(Question).where(Question.run_id == self.run_id))
                await self._insert_questions(s, questions["replace"])
            elif questions:
                for q in questions:
                    await s.execute(update(Question).where(Question.run_id == self.run_id, Question.id == q.id)
                                    .values(status=q.status))
            await self._save_sources(s, ctx)
            await self._save_evidence(s, ctx.store.evidence)
            if "conflicts" in update_:
                await s.execute(delete(ConflictRow).where(ConflictRow.run_id == self.run_id))
                for c in update_["conflicts"]:
                    s.add(ConflictRow(run_id=self.run_id, summary=c.summary, evidence_ids=c.evidence_ids))
            if ctx.store.draft is not None and not self._draft:
                await self._save_draft(s, ctx.store.draft)
            if ctx.store.report is not None and not self._report:
                await self._save_report(s, ctx.store.report)
            await self._save_events(s, ctx)

    async def finish(self, ctx: ResearchContext, status: str, error: dict[str, Any] | None = None) -> None:
        """The run ended (or stopped): save the last events and the final status, and count the searches it
        made in this process against the month's free credits."""
        async with self._lock, transaction(self.sessions) as s:
            await self._save_events(s, ctx)
            if self.counts_searches:
                await add_search_credits(s, searches_made(ctx))
            await s.execute(update(Run).where(Run.id == self.run_id).values(
                status=status, stage=None, error=error, finished_at=datetime.now(UTC), lease_until=None))

    async def pause(self, ctx: ResearchContext) -> None:
        """Paused for plan review: the run waits for the user, not for a runner, so it holds no lease."""
        async with self._lock, transaction(self.sessions) as s:
            await self._save_events(s, ctx)
            if self.counts_searches:
                await add_search_credits(s, searches_made(ctx))
            await s.execute(update(Run).where(Run.id == self.run_id).values(
                status="awaiting_review", stage="review", lease_until=None))
        self._stage = None

    async def flush_events(self, ctx: ResearchContext) -> None:
        async with self._lock, transaction(self.sessions) as s:
            await self._save_events(s, ctx)

    # ── Resuming ─────────────────────────────────────────────────────────────────────────────────────────────
    async def load(self, ctx: ResearchContext) -> None:
        """Before resuming from a checkpoint: refill the store, continue event numbering, restore the budget."""
        async with self.sessions() as s:
            run = await s.get(Run, self.run_id)
            if run is None:
                raise LookupError(f"run {self.run_id} not found")
            if run.plan:                          # the questions live in their own table, with current statuses
                rows = await s.scalars(select(Question).where(Question.run_id == self.run_id)
                                       .order_by(Question.position))
                questions = [ResearchQuestion(id=q.id, question=q.text, why=q.rationale or "", queries=q.queries,
                                              expected_evidence=q.expected_evidence or "", status=q.status)
                             for q in rows]
                ctx.store.plan = PlanResult.model_validate({**run.plan, "questions": questions})
                self._plan = True
            for row in await s.scalars(select(EvidenceRow).where(EvidenceRow.run_id == self.run_id)):
                ctx.store.evidence[row.id] = Evidence(
                    id=row.id, question_id=row.question_id, round=row.round, claim=row.claim,
                    source_url=row.source_url, quote=row.quote, verdict=row.verdict, match=row.match,
                    score=row.score)
                self._evidence.add(row.id)
            report = await s.get(ReportRow, self.run_id)
            if report is not None:
                ctx.store.draft = Draft.model_validate(report.draft)
                self._draft = True
                if report.markdown is not None:
                    ctx.store.report = Report(draft=ctx.store.draft, markdown=report.markdown,
                                              citations=report.citations, quality=report.quality)
                    self._report = True
            self._sources = set(await s.scalars(select(Source.canonical_url).where(Source.run_id == self.run_id)))
            seq = await s.scalar(select(func.max(RunEventRow.seq)).where(RunEventRow.run_id == self.run_id))
            searches = await s.scalar(select(func.count()).select_from(RunEventRow).where(
                RunEventRow.run_id == self.run_id, RunEventRow.type == "tool_call_started",
                RunEventRow.payload["tool"].astext == "web_search"))
        ctx.events.start = int(seq or 0)
        # The run-wide search and page counts carry over, so a restart can't spend the budget twice.
        ctx.budget = RunBudget(DEPTH_LIMITS[run.depth], searches_used=int(searches or 0),
                               pages_used=len(self._sources))

    # ── Writes ───────────────────────────────────────────────────────────────────────────────────────────────
    async def _save_plan(self, s: AsyncSession, plan: PlanResult) -> None:
        await s.execute(update(Run).where(Run.id == self.run_id).values(
            plan=plan.model_dump(mode="json", exclude={"questions"})))
        await self._insert_questions(s, plan.questions)
        self._plan = True

    async def _insert_questions(self, s: AsyncSession, questions: list[ResearchQuestion]) -> None:
        for position, q in enumerate(questions, start=1):
            await s.execute(insert(Question).values(
                run_id=self.run_id, id=q.id, position=position, text=q.question, rationale=q.why,
                queries=q.queries, expected_evidence=q.expected_evidence, status=q.status,
            ).on_conflict_do_nothing())

    async def _save_sources(self, s: AsyncSession, ctx: ResearchContext) -> None:
        new = {url: page for url, page in ctx.log.pages.items() if url not in self._sources}
        if not new:
            return
        first_reader = {}                     # which question read a page first, from the source events
        for event in ctx.events.events:
            if event.type in ("source_added", "source_failed") and "url" in event.payload:
                first_reader.setdefault(canonicalize(event.payload["url"]), event.payload.get("question_id"))
        for url, page in new.items():
            source_id = await s.scalar(insert(Source).values(
                run_id=self.run_id, question_id=first_reader.get(url), url=page.url, canonical_url=url,
                domain=_domain(page.final_url or page.url), title=page.title, published_at=page.published_at,
                retrieved_at=page.retrieved_at, status=page.status, failure_reason=page.reason,
                fetched_via=page.fetched_via, content_hash=page.content_hash, char_count=page.char_count,
            ).on_conflict_do_nothing().returning(Source.id))
            if source_id is not None and page.text:
                s.add(SourceText(source_id=source_id, text=page.text))
            self._sources.add(url)

    async def _save_evidence(self, s: AsyncSession, evidence: dict[str, Evidence]) -> None:
        for item in evidence.values():
            if item.id in self._evidence:
                continue
            await s.execute(insert(EvidenceRow).values(
                run_id=self.run_id, id=item.id, question_id=item.question_id, round=item.round, claim=item.claim,
                source_url=item.source_url, quote=item.quote, verdict=item.verdict, match=item.match,
                score=item.score,
            ).on_conflict_do_nothing())
            self._evidence.add(item.id)

    async def _save_draft(self, s: AsyncSession, draft: Draft) -> None:
        values = {"draft": draft.model_dump(mode="json")}
        await s.execute(insert(ReportRow).values(run_id=self.run_id, **values)
                        .on_conflict_do_update(index_elements=[ReportRow.run_id], set_=values))
        self._draft = True

    async def _save_report(self, s: AsyncSession, report: Report) -> None:
        values = {"draft": report.draft.model_dump(mode="json"), "markdown": report.markdown,
                  "citations": [c.model_dump(mode="json") for c in report.citations],
                  "quality": report.quality.model_dump(mode="json")}
        await s.execute(insert(ReportRow).values(run_id=self.run_id, **values)
                        .on_conflict_do_update(index_elements=[ReportRow.run_id], set_=values))
        self._report = self._draft = True

    async def _save_events(self, s: AsyncSession, ctx: ResearchContext) -> None:
        new = ctx.events.events[self._events:]
        if not new:
            return
        await s.execute(insert(RunEventRow).values([
            {"run_id": self.run_id, "seq": e.seq, "type": e.type, "payload": e.model_dump(mode="json")["payload"],
             "created_at": e.ts} for e in new]).on_conflict_do_nothing())
        self._events += len(new)


def searches_made(ctx: ResearchContext) -> int:
    """Tavily calls this process made for the run (refused searches cost nothing)."""
    return sum(1 for e in ctx.events.events if e.type == "tool_call_finished" and e.payload.get("tool") == "web_search"
               and not str(e.payload.get("outcome", "")).startswith("refused"))


def _domain(url: str) -> str:
    from urllib.parse import urlsplit
    return (urlsplit(url).hostname or url).removeprefix("www.")
