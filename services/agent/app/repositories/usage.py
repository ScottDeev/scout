"""Quotas and capacity (TECH_SPEC §11.2), counted per UTC day.

take_free_run() runs inside the transaction that creates the run. Each counter is one atomic statement:
    INSERT ... ON CONFLICT DO UPDATE SET runs = runs + 1 WHERE runs < limit RETURNING runs
No row back means the limit was reached. Postgres locks the counter row during the update, so two requests
at the same moment can't both take the last free run (tested with concurrent requests). If any check fails,
the caller's transaction rolls back, undoing every increment made before it.
"""
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.db.models import UsageDaily, UsageMonthly


class QuotaExceeded(Exception):
    def __init__(self, reason: str, message: str):
        super().__init__(message)
        self.reason = reason
        self.message = message


def today() -> date:
    return datetime.now(UTC).date()


def resets_at(day: date) -> datetime:
    return datetime.combine(day + timedelta(days=1), time.min, tzinfo=UTC)


async def check_search_credits(s: AsyncSession, searches_needed: int, settings: Settings,
                               day: date | None = None) -> None:
    """Own-key runs without their own Tavily key still search on Scout's monthly credits."""
    if await search_credits_left(s, settings, day or today()) < searches_needed:
        raise QuotaExceeded("search_credits", "Scout's free web searches for this month are used up. "
                                              "Try again next month, or bring your own keys.")


async def take_free_run(s: AsyncSession, user_id: str, searches_needed: int, settings: Settings,
                        day: date | None = None) -> None:
    day = day or today()
    await check_search_credits(s, searches_needed, settings, day)
    for user, limit, reason, message in (
        (None, settings.free_runs_global_per_day, "global_daily",
         "Scout's free runs for today are used up. Try again tomorrow, or bring your own key."),
        (user_id, settings.free_runs_per_user_per_day, "user_daily",
         f"You've used your {settings.free_runs_per_user_per_day} free runs today. Try again tomorrow, "
         "or bring your own key."),
    ):
        stmt = (insert(UsageDaily).values(day=day, user_id=user, runs=1)
                .on_conflict_do_update(constraint="uq_usage_daily_day_user_id", set_={"runs": UsageDaily.runs + 1},
                                       where=UsageDaily.runs < limit)
                .returning(UsageDaily.runs))
        if limit < 1 or (await s.execute(stmt)).first() is None:
            raise QuotaExceeded(reason, message)


async def runs_today(s: AsyncSession, user_id: str | None, day: date | None = None) -> int:
    where = UsageDaily.user_id.is_(None) if user_id is None else UsageDaily.user_id == user_id
    value = await s.scalar(select(UsageDaily.runs).where(UsageDaily.day == (day or today()), where))
    return int(value or 0)


async def search_credits_left(s: AsyncSession, settings: Settings, day: date | None = None) -> int:
    month = (day or today()).replace(day=1)
    used = await s.scalar(select(UsageMonthly.search_credits).where(UsageMonthly.month == month))
    return settings.search_credits_per_month - int(used or 0)


async def add_search_credits(s: AsyncSession, count: int, day: date | None = None) -> None:
    if count <= 0:
        return
    month = (day or today()).replace(day=1)
    await s.execute(insert(UsageMonthly).values(month=month, search_credits=count).on_conflict_do_update(
        index_elements=[UsageMonthly.month], set_={"search_credits": UsageMonthly.search_credits + count}))
