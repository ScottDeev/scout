"""Server-sent events for one run (TECH_SPEC §9.2).

Order matters, so no event is lost or repeated:
1. subscribe to the live bus first (events arriving from now on are queued);
2. send the saved backlog from Postgres after `after`;
3. send the bus's in-memory history (events since the last save, if the run is live here);
4. then live events. Everything is de-duplicated by seq, so overlaps between the three are harmless.

The stream ends after the run's final run_status, when the run stops in this process, or when it is paused for
plan review (nothing happens until the user decides). The client then reconnects with Last-Event-ID.
A comment line every 15 s keeps proxies from closing an idle connection.
"""
import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.models import TERMINAL_STATUSES, Run
from app.repositories import runs as repo
from app.runner.bus import EventBus


def sse(event: dict[str, Any]) -> str:
    data = json.dumps({"seq": event["seq"], "type": event["type"], "ts": event["ts"], "payload": event["payload"]},
                      default=str)
    return f"id: {event['seq']}\nevent: {event['type']}\ndata: {data}\n\n"


def is_final(event: dict[str, Any]) -> bool:
    return event["type"] == "run_status" and event["payload"].get("status") in TERMINAL_STATUSES


async def run_events(run_id: UUID, after: int, sessions: async_sessionmaker[AsyncSession], bus: EventBus,
                     keepalive: float = 15.0) -> AsyncIterator[str]:
    queue = bus.subscribe(run_id)
    last = after
    try:
        async def backlog() -> AsyncIterator[dict[str, Any]]:
            async with sessions() as s:
                saved = await repo.events(s, run_id, last)
            for event in [*saved, *bus.history(run_id)]:
                yield event

        async for event in backlog():
            if event["seq"] > last:
                last = event["seq"]
                yield sse(event)
                if is_final(event):
                    return
        if not bus.is_live(run_id):
            async with sessions() as s:
                run = await s.get(Run, run_id)
            if run is None or run.status in (*TERMINAL_STATUSES, "awaiting_review"):
                return                                   # finished (perhaps with no events), or paused for review
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), keepalive)
            except TimeoutError:
                yield ": keep-alive\n\n"
                continue
            if event is None:                            # the run stopped in this process: send what was saved
                async for saved in backlog():
                    if saved["seq"] > last:
                        last = saved["seq"]
                        yield sse(saved)
                return
            if event["seq"] > last:
                last = event["seq"]
                yield sse(event)
                if is_final(event):
                    return
    finally:
        bus.unsubscribe(run_id, queue)
