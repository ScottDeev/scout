"""The runner: takes runs off the queue and executes them in this process (TECH_SPEC §8).

- **No polling while idle.** It sleeps on an asyncio.Event; creating a run (the API) or finishing one wakes it.
  The only timed wake-up is for a lease that's about to expire (a run a dead process left behind), so Neon's
  free database can sleep when nothing is happening.
- **One run at a time** by default (max_concurrent_runs): 512 MB of memory and free-tier rate limits.
- **Heartbeat:** renews the lease every heartbeat_seconds and notices a cancel requested by another process.
- **Crash recovery:** a run whose lease expired is claimed again. If it has a checkpoint, it resumes from the
  last finished step (RunPersister.load + run_research(resume=True)); otherwise it starts over.
- **Stopping a run** (cancel, time limit) cancels its asyncio task: it stops at the next await, and the last
  checkpoint stays valid. Nothing half-finished is saved, because saving happens at the end of a node.
"""
import asyncio
import contextlib
import logging
from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.db.checkpoints import open_checkpointer
from app.db.models import Run
from app.db.session import transaction
from app.graph.context import ResearchContext
from app.graph.run import run_research
from app.runner import queue
from app.runner.bus import EventBus
from app.runner.keys import KeyVault, OwnKey
from app.runner.persist import RunPersister

log = logging.getLogger(__name__)

ContextFactory = Callable[[Run, OwnKey | None], ResearchContext]


class Runner:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], database_url: str, make_context: ContextFactory,
                 *, max_concurrent: int | None = None, lease_seconds: float | None = None,
                 heartbeat_seconds: float | None = None, max_attempts: int | None = None,
                 keys: KeyVault | None = None, bus: EventBus | None = None):
        settings = get_settings()
        self.sessions = sessions
        self.database_url = database_url
        self.make_context = make_context
        self.max_concurrent = max_concurrent or settings.max_concurrent_runs
        self.lease_seconds = lease_seconds or settings.lease_seconds
        self.heartbeat_seconds = heartbeat_seconds or settings.heartbeat_seconds
        self.max_attempts = max_attempts or settings.max_attempts
        self.keys = keys if keys is not None else KeyVault()               # own keys, in memory only (TECH_SPEC §11.3)
        self.bus = bus or EventBus()                 # live events for SSE subscribers
        self._wake = asyncio.Event()
        self._tasks: dict[UUID, asyncio.Task] = {}
        self._cancelled: set[UUID] = set()
        self._loop_task: asyncio.Task | None = None
        self._timer: asyncio.TimerHandle | None = None

    # ── Lifecycle ────────────────────────────────────────────────────────────────────────────────────────────
    def start(self) -> None:
        """Start the loop. Its first pass also recovers runs a previous process left behind."""
        self._loop_task = asyncio.create_task(self._loop(), name="runner")

    async def stop(self) -> None:
        """Shut down: stop claiming, and stop running runs without marking them. Their leases expire, and the
        next process resumes them from their checkpoints."""
        if self._timer is not None:
            self._timer.cancel()
        if self._loop_task is not None:
            self._loop_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._loop_task
        for task in list(self._tasks.values()):
            task.cancel()
        await asyncio.gather(*self._tasks.values(), return_exceptions=True)

    def wake(self) -> None:
        """Called after a run is created (or resumed by the user)."""
        self._wake.set()

    def cancel(self, run_id: UUID) -> bool:
        """Stop a run running here, now (the API calls this after request_cancel). False if it isn't here."""
        task = self._tasks.get(run_id)
        if task is None:
            return False
        self._cancelled.add(run_id)
        task.cancel()
        return True

    @property
    def running(self) -> set[UUID]:
        return set(self._tasks)

    async def idle(self) -> None:
        """Wait until nothing is running (for tests and shutdown)."""
        while self._tasks:
            await asyncio.gather(*self._tasks.values(), return_exceptions=True)

    # ── The loop ─────────────────────────────────────────────────────────────────────────────────────────────
    async def _loop(self) -> None:
        while True:
            self._wake.clear()                       # before claiming: a wake during the claim isn't lost
            while len(self._tasks) < self.max_concurrent:
                async with transaction(self.sessions) as s:
                    run = await queue.claim(s, self.lease_seconds)
                if run is None:
                    await self._wake_at_next_expiry()
                    break
                task = asyncio.create_task(self._execute(run), name=f"run-{run.id}")
                self._tasks[run.id] = task
                task.add_done_callback(lambda _t, run_id=run.id: self._done(run_id))
            await self._wake.wait()

    def _done(self, run_id: UUID) -> None:
        self._tasks.pop(run_id, None)
        self._cancelled.discard(run_id)
        self._wake.set()                              # a slot is free: look for the next run

    async def _wake_at_next_expiry(self) -> None:
        async with self.sessions() as s:
            expiry = await queue.next_lease_expiry(s)
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        if expiry is not None:
            delay = max((expiry - datetime.now(UTC)).total_seconds(), 0) + 0.5
            self._timer = asyncio.get_running_loop().call_later(delay, self._wake.set)

    # ── One run ──────────────────────────────────────────────────────────────────────────────────────────────
    async def _execute(self, run: Run) -> None:
        own = self.keys.get(run.id)
        # Searches on the user's own Tavily key don't use Scout's monthly credits.
        persister = RunPersister(self.sessions, run.id, counts_searches=not (own and own.tavily))
        ctx: ResearchContext | None = None
        self.bus.open(run.id)
        try:
            refusal = self._refuse(run)
            if refusal is not None:
                status, error = refusal
                await persister.finish(ResearchContext(search=None, reader=None, worker=None), status, error)
                return
            ctx = self.make_context(run, own)
            ctx.persist = persister
            ctx.events.listeners.append(lambda event: self.bus.publish(run.id, event.model_dump(mode="json")))
            heartbeat = asyncio.create_task(self._heartbeat(run.id), name=f"heartbeat-{run.id}")
            try:
                async with asyncio.timeout(run.limits.get("time_limit_s", 600)), \
                        open_checkpointer(self.database_url) as saver:
                    config = {"configurable": {"thread_id": str(run.id)}}
                    resume = await saver.aget_tuple(config) is not None
                    if resume:
                        await persister.load(ctx)
                    await run_research(run.objective, run.depth, ctx, run_id=str(run.id),
                                       instructions=run.instructions, checkpointer=saver, resume=resume,
                                       review_plan=run.review_plan, resume_value=run.review_decision)
            finally:
                heartbeat.cancel()
        except asyncio.CancelledError:
            if run.id not in self._cancelled:        # shutdown: leave the run for the next process
                raise
            await self._end(persister, ctx, "cancelled", {"reason": "cancelled_by_user"})
        except TimeoutError:
            await self._end(persister, ctx, "failed", {"reason": "time_limit",
                                                       "seconds": run.limits.get("time_limit_s")})
        except Exception:                            # run_research has already recorded it as failed
            log.exception("run %s failed", run.id)
        finally:
            self.keys.drop(run.id, own)              # ended, paused, failed or shutting down: forget the key
            self.bus.close(run.id)
            for close in ctx.closers if ctx is not None else ():
                with contextlib.suppress(Exception):
                    await close()

    def _refuse(self, run: Run) -> tuple[str, dict] | None:
        """Runs that must not start (again), with the status and reason to record instead."""
        if run.cancel_requested:
            return "cancelled", {"reason": "cancelled_by_user"}
        if run.attempts > self.max_attempts:
            return "failed", {"reason": "too_many_attempts", "attempts": run.attempts - 1}
        if run.mode == "byok" and not self.keys.has(run.id):
            # The key was only ever in the memory of the process that died (TECH_SPEC §11.3).
            return "failed", {"reason": "key_required_to_resume"}
        return None

    async def _end(self, persister: RunPersister, ctx: ResearchContext | None, status: str, error: dict) -> None:
        if ctx is not None:
            ctx.events.emit("run_status", status=status, reason=error["reason"])
        await persister.finish(ctx or ResearchContext(search=None, reader=None, worker=None), status, error)

    async def _heartbeat(self, run_id: UUID) -> None:
        while True:
            await asyncio.sleep(self.heartbeat_seconds)
            async with transaction(self.sessions) as s:
                cancel = await queue.renew(s, run_id, self.lease_seconds)
            if cancel:                               # asked for by another process, or an API on another instance
                self.cancel(run_id)
                return
