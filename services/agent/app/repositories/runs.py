"""Creating and reading runs. The API (step 3.4) and the runner (step 3.3) use these; tests use them too."""
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import DEPTH_LIMITS, Depth
from app.db.models import Run, RunEventRow, User


async def ensure_user(session: AsyncSession, user_id: str) -> None:
    await session.execute(insert(User).values(id=user_id).on_conflict_do_nothing())


async def create_run(session: AsyncSession, owner_id: str, objective: str, depth: Depth, *,
                     instructions: str | None = None, mode: str = "free", review_plan: bool = False,
                     models: dict[str, Any] | None = None) -> Run:
    """A queued run, with its depth limits frozen on the row (a later config change can't alter it)."""
    await ensure_user(session, owner_id)
    run = Run(owner_id=owner_id, objective=objective, depth=depth, instructions=instructions, mode=mode,
              review_plan=review_plan, limits=DEPTH_LIMITS[depth].model_dump(), models=models)
    session.add(run)
    await session.flush()
    await session.refresh(run)
    return run


async def get_run(session: AsyncSession, run_id: UUID) -> Run | None:
    return await session.get(Run, run_id)


async def last_seq(session: AsyncSession, run_id: UUID) -> int:
    value = await session.scalar(select(func.max(RunEventRow.seq)).where(RunEventRow.run_id == run_id))
    return int(value or 0)


async def events(session: AsyncSession, run_id: UUID, after: int = 0) -> list[dict[str, Any]]:
    rows = await session.scalars(select(RunEventRow).where(RunEventRow.run_id == run_id, RunEventRow.seq > after)
                                 .order_by(RunEventRow.seq))
    return [{"seq": r.seq, "type": r.type, "payload": r.payload, "ts": r.created_at} for r in rows]
