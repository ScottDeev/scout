"""In-process event bus: live run events to SSE subscribers (TECH_SPEC §9.2).

One process runs the runs and serves the browsers (Render free tier: one instance), so a dictionary of
asyncio queues is enough: no Redis pub/sub. Events are saved to Postgres only at node boundaries, so the bus
also keeps every event of a run that's live here: a browser that connects mid-step gets the saved backlog,
then this history, then live events, with no gap (api/stream.py).
"""
import asyncio
from typing import Any
from uuid import UUID


class EventBus:
    def __init__(self) -> None:
        self._subscribers: dict[UUID, set[asyncio.Queue]] = {}
        self._history: dict[UUID, list[dict[str, Any]]] = {}

    def open(self, run_id: UUID) -> None:
        """A run starts in this process."""
        self._history[run_id] = []

    def publish(self, run_id: UUID, event: dict[str, Any]) -> None:
        self._history.setdefault(run_id, []).append(event)
        for queue in self._subscribers.get(run_id, ()):
            queue.put_nowait(event)

    def close(self, run_id: UUID) -> None:
        """The run stopped here (finished, cancelled, or the process is shutting down)."""
        self._history.pop(run_id, None)
        for queue in self._subscribers.get(run_id, ()):
            queue.put_nowait(None)                     # tells the stream to check the database and end

    def is_live(self, run_id: UUID) -> bool:
        return run_id in self._history

    def history(self, run_id: UUID) -> list[dict[str, Any]]:
        return list(self._history.get(run_id, ()))

    def subscribe(self, run_id: UUID) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue()
        self._subscribers.setdefault(run_id, set()).add(queue)
        return queue

    def unsubscribe(self, run_id: UUID, queue: asyncio.Queue) -> None:
        subscribers = self._subscribers.get(run_id)
        if subscribers is not None:
            subscribers.discard(queue)
            if not subscribers:
                del self._subscribers[run_id]

    def subscribers(self, run_id: UUID) -> int:
        return len(self._subscribers.get(run_id, ()))
