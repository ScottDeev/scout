"""Run events (TECH_SPEC §9.1): what happened in a run, in order, small enough to stream and replay.

Every event has `seq`, `type`, `ts` and a small `payload`. Never page text or the full report: those are
fetched by id. In Phase 3 the log is saved to Postgres and pushed to the browser over SSE; the live view
and replay then share one reducer, `(state, event) -> state`.
"""
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel

from app.core.redact import redact_obj

EventType = Literal[
    "run_status", "node_started", "node_finished", "plan_ready", "plan_review_requested", "round_started",
    "tool_call_started", "tool_call_finished", "source_added", "source_failed", "evidence_added",
    "assessment", "conflict_found", "model_call", "model_fallback",
    "report_started", "report_delta", "report_ready", "quality", "error",
]


class RunEvent(BaseModel):
    seq: int
    type: EventType
    ts: datetime
    payload: dict[str, Any]


class EventLog:
    """The run's events, in order. Listeners see each event as it happens (the terminal command prints them; the
    service publishes them to browsers through app/runner/bus.py);
    a RunPersister saves them to run_events at each node boundary (app/runner/persist.py)."""

    def __init__(self, listener: Callable[[RunEvent], None] | None = None, start: int = 0):
        self.events: list[RunEvent] = []
        self.start = start             # a resumed run continues after the last saved seq
        self.listeners: list[Callable[[RunEvent], None]] = [listener] if listener else []

    def emit(self, type_: EventType, **payload: Any) -> RunEvent:
        event = RunEvent(seq=self.start + len(self.events) + 1, type=type_, ts=datetime.now(UTC),
                         payload=redact_obj(payload))    # no key in an event, ever (TECH_SPEC §11.3)
        self.events.append(event)
        for listener in self.listeners:
            listener(event)
        return event

    def of(self, type_: EventType) -> list[RunEvent]:
        return [e for e in self.events if e.type == type_]
