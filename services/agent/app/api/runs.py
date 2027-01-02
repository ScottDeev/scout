"""Run endpoints (TECH_SPEC §10). Every {id} route is owner-scoped: someone else's run is a 404, the same
answer as a run that doesn't exist, so ids can't be probed."""
from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import schemas
from app.api.stream import run_events
from app.core.auth import current_user
from app.core.config import DEPTH_LIMITS
from app.db.models import ConflictRow, EvidenceRow, Question, ReportRow, Run, Source
from app.db.session import transaction
from app.llm.key_check import KeyRejected
from app.repositories import runs as repo
from app.repositories import usage
from app.runner import queue
from app.runner.keys import OwnKey

router = APIRouter(prefix="/api/runs", tags=["runs"])


async def session(request: Request):
    async with request.app.state.sessions() as s:
        yield s


User = Annotated[str, Depends(current_user)]
DB = Annotated[AsyncSession, Depends(session)]


async def owned(run_id: UUID, user: User, s: DB) -> Run:
    run = await s.get(Run, run_id)
    if run is None or run.owner_id != user:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "run not found")
    return run


Owned = Annotated[Run, Depends(owned)]

PROVIDERS = ("google_genai", "openai", "anthropic", "groq")


class KeyHeaders:
    """The own-key headers (TECH_SPEC §11.3). Read per request, never stored; `Header` values aren't logged."""
    def __init__(self, x_provider: Annotated[str | None, Header()] = None,
                 x_provider_key: Annotated[str | None, Header()] = None,
                 x_tavily_key: Annotated[str | None, Header()] = None):
        self.provider, self.key, self.tavily = x_provider, x_provider_key, x_tavily_key

    def own_key(self, strong: str | None = None, cheap: str | None = None) -> OwnKey | None:
        if not self.key:
            return None
        if self.provider not in PROVIDERS:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                                f"X-Provider must be one of {', '.join(PROVIDERS)}")
        if len(self.key) > 512 or (self.tavily and len(self.tavily) > 512):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "key too long")
        return OwnKey.build(self.provider, self.key, strong, cheap, self.tavily)


Keys = Annotated[KeyHeaders, Depends()]


async def checked(request: Request, own: OwnKey) -> None:
    try:
        await request.app.state.check_key(own)
    except KeyRejected as rejected:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, {"reason": rejected.reason,
                                                          "message": rejected.message}) from None


def key_for(run: Run, keys: KeyHeaders) -> OwnKey:
    """The key resent for an own-key run (plan approval, resume): same provider and models as at creation."""
    models = run.models or {}
    if not keys.key:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, {"reason": "key_required",
                                                          "message": "This run uses your own key. Enter it again."})
    if keys.provider != models.get("provider"):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "X-Provider must match the run's provider")
    return keys.own_key(models.get("strong"), models.get("cheap"))


@router.post("", status_code=status.HTTP_202_ACCEPTED, response_model=schemas.Created,
             responses={429: {"description": "a quota is used up"}})
async def create(body: schemas.CreateRun, request: Request, user: User, keys: Keys):
    """Queue a run and return at once; the runner picks it up. The quota check, its counters and the new run
    are one transaction: a run is counted if and only if it was created.

    With the own-key headers, the key is checked with one tiny call first, the free quotas don't apply (Scout's
    search credits still do, unless X-Tavily-Key is sent), and the key goes to the in-memory vault only."""
    settings = request.app.state.settings
    own = keys.own_key(body.strong_model, body.cheap_model)
    if own is None and body.depth == "deep":
        raise HTTPException(status.HTTP_403_FORBIDDEN, {"reason": "deep_needs_own_key",
                                                        "message": "Deep research needs your own key."})
    if own is not None:
        await checked(request, own)
    searches = DEPTH_LIMITS[body.depth].searches
    placed = None
    try:
        async with transaction(request.app.state.sessions) as s:
            await repo.ensure_user(s, user)
            if own is None:
                await usage.take_free_run(s, user, searches, settings)
            elif own.tavily is None:
                await usage.check_search_credits(s, searches, settings)
            run = await repo.create_run(s, user, body.objective, body.depth, instructions=body.instructions,
                                        review_plan=body.review_plan, mode="byok" if own else "free",
                                        models=own.models() if own else None)
            if own is not None:               # before the commit: a runner can't claim the run without its key
                request.app.state.keys.put(run.id, own)
                placed = run.id
    except usage.QuotaExceeded as exceeded:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            {"reason": exceeded.reason, "message": exceeded.message}) from None
    except BaseException:
        if placed is not None:                # the run was never created: forget the key
            request.app.state.keys.drop(placed, own)
        raise
    request.app.state.runner.wake()
    return schemas.Created(run_id=run.id, status=run.status)


@router.get("", response_model=schemas.RunList)
async def list_runs(user: User, s: DB,
                    limit: int = Query(20, ge=1, le=100), before: datetime | None = None):
    query = select(Run).where(Run.owner_id == user).order_by(Run.created_at.desc()).limit(limit)
    if before is not None:
        query = query.where(Run.created_at < before)
    runs = (await s.scalars(query)).all()
    return schemas.RunList(runs=[schemas.RunSummary.model_validate(r, from_attributes=True) for r in runs],
                           next_before=runs[-1].created_at if len(runs) == limit else None)


@router.get("/{run_id}", response_model=schemas.RunDetail)
async def detail(run: Owned, s: DB):
    questions = (await s.scalars(select(Question).where(Question.run_id == run.id)
                                 .order_by(Question.position))).all()

    async def count(model, *where) -> int:
        return await s.scalar(select(func.count()).select_from(model).where(model.run_id == run.id, *where))

    counts = {"sources": await count(Source), "sources_ok": await count(Source, Source.status == "ok"),
              "evidence": await count(EvidenceRow),
              "verified": await count(EvidenceRow, EvidenceRow.verdict == "verified"),
              "conflicts": await count(ConflictRow)}
    report = await s.get(ReportRow, run.id)
    return schemas.RunDetail(
        **schemas.RunSummary.model_validate(run, from_attributes=True).model_dump(),
        instructions=run.instructions, stage=run.stage, review_plan=run.review_plan, limits=run.limits,
        usage=run.usage, error=run.error, started_at=run.started_at,
        questions=[schemas.QuestionOut.model_validate(q, from_attributes=True) for q in questions],
        counts=counts, has_report=report is not None and report.markdown is not None)


@router.get("/{run_id}/events")
async def events(request: Request, run: Owned, after: int = Query(0, ge=0),
                 last_event_id: str | None = Header(default=None)):
    """SSE. Reconnecting clients send Last-Event-ID (or ?after=) and get only what they missed."""
    if last_event_id and last_event_id.isdigit():
        after = max(after, int(last_event_id))
    state = request.app.state
    stream = run_events(run.id, after, state.sessions, state.runner.bus, keepalive=state.settings.sse_keepalive_seconds)
    return StreamingResponse(stream, media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/{run_id}/sources", response_model=list[schemas.SourceOut])
async def sources(run: Owned, s: DB):
    rows = await s.scalars(select(Source).where(Source.run_id == run.id).order_by(Source.retrieved_at))
    return [schemas.SourceOut.model_validate(r, from_attributes=True) for r in rows]


@router.get("/{run_id}/evidence", response_model=schemas.EvidenceList)
async def evidence(run: Owned, s: DB):
    items = await s.scalars(select(EvidenceRow).where(EvidenceRow.run_id == run.id).order_by(EvidenceRow.created_at))
    conflicts = await s.scalars(select(ConflictRow).where(ConflictRow.run_id == run.id).order_by(ConflictRow.id))
    return schemas.EvidenceList(
        evidence=[schemas.EvidenceOut.model_validate(e, from_attributes=True) for e in items],
        conflicts=[schemas.ConflictOut.model_validate(c, from_attributes=True) for c in conflicts])


@router.get("/{run_id}/report", response_model=schemas.ReportOut)
async def report(run: Owned, s: DB):
    row = await s.get(ReportRow, run.id)
    if row is None or row.markdown is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "report not ready")
    return schemas.ReportOut.model_validate(row, from_attributes=True)


@router.post("/{run_id}/plan", status_code=status.HTTP_202_ACCEPTED, response_model=schemas.CancelOut)
async def review_plan(body: schemas.PlanDecision, request: Request, run: Owned, keys: Keys):
    """Approve or edit a plan paused for review. The run goes back in the queue and resumes from its
    checkpoint with this decision; the decision stays on the run as the record of what the user chose."""
    if not body.approve and not body.questions:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "approve the plan or send edited questions")
    limit = DEPTH_LIMITS[run.depth].questions
    if body.questions and len(body.questions) > limit:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"a {run.depth} run has at most {limit} questions")
    own = key_for(run, keys) if run.mode == "byok" else None
    if own is not None:                          # in the vault before the run is queued, so the runner finds it
        request.app.state.keys.put(run.id, own)
    async with transaction(request.app.state.sessions) as s:
        queued = (await s.execute(
            update(Run).where(Run.id == run.id, Run.status == "awaiting_review")
            .values(status="queued", review_decision=body.model_dump(mode="json", exclude_none=True))
            .returning(Run.id))).first()
    if queued is None:
        if own is not None:
            request.app.state.keys.drop(run.id, own)
        raise HTTPException(status.HTTP_409_CONFLICT, f"run is {run.status}, not waiting for review")
    request.app.state.runner.wake()
    return schemas.CancelOut(status="queued")


@router.post("/{run_id}/resume", status_code=status.HTTP_202_ACCEPTED, response_model=schemas.CancelOut)
async def resume(request: Request, run: Owned, keys: Keys):
    """Resume an own-key run that stopped because its key was lost in a restart (`key_required_to_resume`).
    It continues from its last checkpoint; the key is checked again first."""
    if run.mode != "byok" or run.status != "failed" or (run.error or {}).get("reason") != "key_required_to_resume":
        raise HTTPException(status.HTTP_409_CONFLICT, "only an own-key run stopped by a restart can be resumed")
    own = key_for(run, keys)
    await checked(request, own)
    request.app.state.keys.put(run.id, own)
    async with transaction(request.app.state.sessions) as s:
        queued = (await s.execute(
            update(Run).where(Run.id == run.id, Run.status == "failed",
                              Run.error["reason"].astext == "key_required_to_resume")
            .values(status="queued", error=None, finished_at=None, attempts=0)
            .returning(Run.id))).first()
    if queued is None:
        request.app.state.keys.drop(run.id, own)
        raise HTTPException(status.HTTP_409_CONFLICT, "run was already resumed")
    request.app.state.runner.wake()
    return schemas.CancelOut(status="queued")


@router.post("/{run_id}/cancel", status_code=status.HTTP_202_ACCEPTED, response_model=schemas.CancelOut)
async def cancel(request: Request, run: Owned):
    async with transaction(request.app.state.sessions) as s:
        new_status = await queue.request_cancel(s, run.id)
    if new_status is None:
        raise HTTPException(status.HTTP_409_CONFLICT, f"run already {run.status}")
    request.app.state.runner.cancel(run.id)       # running here: stop now (elsewhere: its heartbeat sees the flag)
    return schemas.CancelOut(status="cancelled" if new_status == "cancelled" else "cancelling")
