"""The job queue is the `runs` table (TECH_SPEC §8): no Redis, no separate broker.

- claim(): take the oldest runnable run with FOR UPDATE SKIP LOCKED, so two runners (or two instances) can
  never take the same row; each skips rows the other has locked instead of waiting for them.
- A claimed run carries a **lease**: it belongs to this runner until lease_until. The heartbeat renews it.
  If the process dies, the lease runs out and the run becomes claimable again: that's crash recovery.
- Cancelling a queued run ends it at once; cancelling a running one sets a flag the heartbeat sees.
"""
from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import TERMINAL_STATUSES, Run

# Runnable: queued, or started but abandoned (lease expired). Never finished runs, and never runs paused for
# plan review: those wait for the user, not for a runner.
CLAIM = text("""
UPDATE runs SET
    status = CASE WHEN status = 'queued' THEN 'planning' ELSE status END,
    lease_until = now() + make_interval(secs => :lease),
    attempts = attempts + 1,
    started_at = coalesce(started_at, now())
WHERE id = (
    SELECT id FROM runs
    WHERE status = 'queued'
       OR (status NOT IN ('completed', 'failed', 'cancelled', 'awaiting_review') AND lease_until < now())
    ORDER BY created_at
    FOR UPDATE SKIP LOCKED
    LIMIT 1)
RETURNING id
""")


async def claim(session: AsyncSession, lease_seconds: float) -> Run | None:
    run_id = (await session.execute(CLAIM, {"lease": lease_seconds})).scalar_one_or_none()
    if run_id is None:
        return None
    return await session.get(Run, run_id, populate_existing=True)


async def renew(session: AsyncSession, run_id: UUID, lease_seconds: float) -> bool | None:
    """Extend the lease. Returns whether cancellation was requested, or None if the run is no longer ours to
    run (finished, or gone)."""
    row = (await session.execute(
        update(Run).where(Run.id == run_id, Run.status.not_in(TERMINAL_STATUSES))
        .values(lease_until=func.now() + func.make_interval(0, 0, 0, 0, 0, 0, lease_seconds))
        .returning(Run.cancel_requested))).first()
    return None if row is None else bool(row[0])


async def request_cancel(session: AsyncSession, run_id: UUID) -> str | None:
    """Queued (or paused) runs end now; running ones are flagged for the runner. Returns the new status."""
    row = (await session.execute(
        update(Run).where(Run.id == run_id, Run.status.in_(("queued", "awaiting_review")))
        .values(status="cancelled", cancel_requested=True, finished_at=func.now(), lease_until=None)
        .returning(Run.status))).first()
    if row is not None:
        return row[0]
    row = (await session.execute(
        update(Run).where(Run.id == run_id, Run.status.not_in(TERMINAL_STATUSES))
        .values(cancel_requested=True).returning(Run.status))).first()
    return None if row is None else row[0]


async def next_lease_expiry(session: AsyncSession) -> datetime | None:
    """When the soonest abandoned-looking run becomes claimable: the runner sets one wake-up for then,
    instead of polling."""
    return await session.scalar(select(func.min(Run.lease_until)).where(
        Run.status.not_in((*TERMINAL_STATUSES, "awaiting_review")), Run.lease_until.is_not(None)))
