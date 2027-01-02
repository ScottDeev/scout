"""The queue and the runner (TECH_SPEC §8) against a real Postgres, with scripted models: no network.

Needs TEST_DATABASE_URL, like tests/test_db.py.
"""
import asyncio

import pytest
from sqlalchemy import text, update

from app.db.checkpoints import open_checkpointer
from app.db.models import Run
from app.db.session import make_sessions, transaction
from app.graph.run import run_research
from app.repositories.runs import create_run
from app.runner import queue
from app.runner.runner import Runner
from app.tools.fixtures import FixtureSearch
from tests.fakes import RoutedChatModel, ScriptedChatModel
from tests.test_db import URL, engine, needs_db  # noqa: F401  (engine is a fixture)
from tests.test_graph import context, report_reply
from tests.test_persist import OBJECTIVE, Crash, CrashingPersister, full_context

pytestmark = needs_db


class HangingSearch(FixtureSearch):
    """A search that never returns: keeps a run busy so it can be cancelled or timed out."""
    def __init__(self):
        pass

    async def search(self, query, max_results=5):
        await asyncio.sleep(3600)


def hanging_context(run, own=None):
    ctx = full_context()
    ctx.search = HangingSearch()
    return ctx


async def new_run(sessions, **kwargs):
    async with transaction(sessions) as s:
        return (await create_run(s, "user_1", OBJECTIVE, "quick", **kwargs)).id


async def status(sessions, run_id):
    async with sessions() as s:
        run = await s.get(Run, run_id, populate_existing=True)
        return run.status, (run.error or {}).get("reason"), run.lease_until


async def wait_for(sessions, run_id, wanted, timeout=10.0):
    async with asyncio.timeout(timeout):
        while (await status(sessions, run_id))[0] not in wanted:
            await asyncio.sleep(0.02)


def runner(sessions, make_context=lambda run, own=None: full_context(), **kwargs):
    return Runner(sessions, URL, make_context, **{"heartbeat_seconds": 30, **kwargs})


# ── The queue ────────────────────────────────────────────────────────────────────────────────────────────────
async def test_claims_the_oldest_queued_run_once(engine):  # noqa: F811
    sessions = make_sessions(engine)
    first, second = await new_run(sessions), await new_run(sessions)
    async with transaction(sessions) as s:
        run = await queue.claim(s, 60)
    assert run.id == first and run.status == "planning" and run.attempts == 1 and run.lease_until is not None
    async with transaction(sessions) as s:
        assert (await queue.claim(s, 60)).id == second
    async with transaction(sessions) as s:
        assert await queue.claim(s, 60) is None


async def test_two_runners_claiming_at_once_never_get_the_same_run(engine):  # noqa: F811
    sessions = make_sessions(engine)
    ids = {await new_run(sessions) for _ in range(6)}

    async def claim_one():
        async with transaction(sessions) as s:
            run = await queue.claim(s, 60)
            await asyncio.sleep(0.05)                          # hold the row lock while the others claim
            return run.id if run else None

    claimed = await asyncio.gather(*(claim_one() for _ in range(6)))
    assert sorted(map(str, claimed)) == sorted(map(str, ids))   # each run exactly once: SKIP LOCKED


async def test_only_abandoned_runs_are_claimed_again(engine):  # noqa: F811
    sessions = make_sessions(engine)
    runs = {name: await new_run(sessions) for name in ("abandoned", "alive", "review", "done")}
    async with transaction(sessions) as s:
        set_ = "UPDATE runs SET status=:st, lease_until=now() + make_interval(secs => :l) WHERE id=:id"
        await s.execute(text(set_), {"st": "researching", "l": -5, "id": runs["abandoned"]})
        await s.execute(text(set_), {"st": "researching", "l": 60, "id": runs["alive"]})
        await s.execute(text(set_), {"st": "awaiting_review", "l": -5, "id": runs["review"]})
        await s.execute(text(set_), {"st": "completed", "l": -5, "id": runs["done"]})
    async with transaction(sessions) as s:
        run = await queue.claim(s, 60)
        assert run.id == runs["abandoned"] and run.status == "researching"   # keeps its stage
    async with transaction(sessions) as s:
        assert await queue.claim(s, 60) is None


async def test_cancelling_a_queued_run_ends_it_at_once(engine):  # noqa: F811
    sessions = make_sessions(engine)
    run_id = await new_run(sessions)
    async with transaction(sessions) as s:
        assert await queue.request_cancel(s, run_id) == "cancelled"
    async with transaction(sessions) as s:
        assert await queue.claim(s, 60) is None                 # the runner never sees it


# ── The runner ───────────────────────────────────────────────────────────────────────────────────────────────
async def test_a_queued_run_is_executed_and_released(engine):  # noqa: F811
    sessions = make_sessions(engine)
    r = runner(sessions)
    r.start()
    try:
        run_id = await new_run(sessions)
        r.wake()
        await wait_for(sessions, run_id, {"completed", "failed"})
        await r.idle()
    finally:
        await r.stop()
    status_, _, lease = await status(sessions, run_id)
    assert status_ == "completed" and lease is None


async def test_runs_wait_their_turn_one_at_a_time(engine):  # noqa: F811
    sessions = make_sessions(engine)
    ids = [await new_run(sessions) for _ in range(2)]
    seen = []
    r = runner(sessions, make_context=lambda run, own=None: (seen.append(len(r.running)), full_context())[1])
    r.start()
    try:
        for run_id in ids:
            await wait_for(sessions, run_id, {"completed"})
        await r.idle()
    finally:
        await r.stop()
    assert seen == [1, 1]                                       # never two at once


async def test_a_run_left_by_a_dead_process_is_resumed_from_its_checkpoint(engine):  # noqa: F811
    sessions = make_sessions(engine)
    run_id = await new_run(sessions)
    first = full_context()                                      # the "old process": dies at the start of write
    first.persist = CrashingPersister(sessions, run_id, crash_at="write")
    async with open_checkpointer(URL) as saver:
        with pytest.raises(Crash):
            await run_research(OBJECTIVE, "quick", first, run_id=str(run_id), checkpointer=saver)
    async with transaction(sessions) as s:                      # its lease has run out
        await s.execute(update(Run).where(Run.id == run_id).values(
            attempts=1, lease_until=text("now() - interval '1 second'")))

    def new_process(run, own=None):                                       # planner and agents would fail if called
        ctx = context(RoutedChatModel(scripts={}), planner=ScriptedChatModel(replies=[]))
        ctx.writer = ScriptedChatModel(replies=[report_reply("q1-e1", "q2-e1")])
        made.append(ctx)
        return ctx

    made = []
    r = runner(sessions, make_context=new_process)
    r.start()                                                   # startup recovery: no wake() needed
    try:
        await wait_for(sessions, run_id, {"completed", "failed"})
        await r.idle()
    finally:
        await r.stop()
    assert (await status(sessions, run_id))[0] == "completed"
    assert made[0].planner.calls == [] and made[0].worker.calls == []


async def test_a_run_can_be_cancelled_while_running(engine):  # noqa: F811
    sessions = make_sessions(engine)
    r = runner(sessions, make_context=hanging_context)
    r.start()
    try:
        run_id = await new_run(sessions)
        r.wake()
        await wait_for(sessions, run_id, {"researching"})
        async with transaction(sessions) as s:
            assert await queue.request_cancel(s, run_id) == "researching"   # running: only flagged
        assert r.cancel(run_id)
        await wait_for(sessions, run_id, {"cancelled"})
        await r.idle()
    finally:
        await r.stop()
    assert (await status(sessions, run_id))[:2] == ("cancelled", "cancelled_by_user")


async def test_a_cancel_from_another_process_is_seen_by_the_heartbeat(engine):  # noqa: F811
    sessions = make_sessions(engine)
    r = runner(sessions, make_context=hanging_context, heartbeat_seconds=0.05)
    r.start()
    try:
        run_id = await new_run(sessions)
        r.wake()
        await wait_for(sessions, run_id, {"researching"})
        async with transaction(sessions) as s:                  # the flag only: no r.cancel() in this process
            await queue.request_cancel(s, run_id)
        await wait_for(sessions, run_id, {"cancelled"})
        await r.idle()
    finally:
        await r.stop()


async def test_the_heartbeat_keeps_renewing_the_lease(engine):  # noqa: F811
    sessions = make_sessions(engine)
    r = runner(sessions, make_context=hanging_context, heartbeat_seconds=0.05, lease_seconds=1)
    r.start()
    try:
        run_id = await new_run(sessions)
        r.wake()
        await wait_for(sessions, run_id, {"researching"})
        _, _, before = await status(sessions, run_id)
        await asyncio.sleep(0.3)
        _, _, after = await status(sessions, run_id)
        assert after > before                                   # still ours: nobody else may claim it
        r.cancel(run_id)
        await r.idle()
    finally:
        await r.stop()


async def test_a_run_over_its_time_limit_is_stopped(engine):  # noqa: F811
    sessions = make_sessions(engine)
    run_id = await new_run(sessions)
    async with transaction(sessions) as s:
        await s.execute(text("UPDATE runs SET limits = jsonb_set(limits, '{time_limit_s}', '0.3') WHERE id=:id"),
                        {"id": run_id})
    r = runner(sessions, make_context=hanging_context)
    r.start()
    try:
        await wait_for(sessions, run_id, {"failed"})
        await r.idle()
    finally:
        await r.stop()
    assert (await status(sessions, run_id))[:2] == ("failed", "time_limit")


@pytest.mark.parametrize("setup, reason", [
    ("UPDATE runs SET attempts = 3 WHERE id=:id", "too_many_attempts"),      # the claim makes it 4
    ("UPDATE runs SET mode = 'byok' WHERE id=:id", "key_required_to_resume"),
])
async def test_runs_that_must_not_start_again_are_failed_with_a_reason(engine, setup, reason):  # noqa: F811
    sessions = make_sessions(engine)
    run_id = await new_run(sessions)
    async with transaction(sessions) as s:
        await s.execute(text(setup), {"id": run_id})
    called = []
    r = runner(sessions, make_context=lambda run, own=None: called.append(run) or full_context())
    r.start()
    try:
        await wait_for(sessions, run_id, {"failed"})
        await r.idle()
    finally:
        await r.stop()
    assert (await status(sessions, run_id))[:2] == ("failed", reason) and called == []


async def test_shutdown_leaves_running_runs_for_the_next_process(engine):  # noqa: F811
    sessions = make_sessions(engine)
    r = runner(sessions, make_context=hanging_context)
    r.start()
    run_id = await new_run(sessions)
    r.wake()
    await wait_for(sessions, run_id, {"researching"})
    await r.stop()
    status_, _, lease = await status(sessions, run_id)
    assert status_ == "researching" and lease is not None       # not failed: its lease expires, then it resumes
