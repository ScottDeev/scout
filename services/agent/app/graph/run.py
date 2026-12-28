"""Run Scout once: the single entry point for the terminal command now, and the worker in Phase 3.

Emits run_status around the graph, so a viewer knows when a run starts and how it ended.
"""
import time

from app.core.config import Depth
from app.graph.build import build_graph
from app.graph.context import ResearchContext
from app.graph.state import ResearchState


async def run_research(objective: str, depth: Depth, ctx: ResearchContext, *, run_id: str,
                       instructions: str | None = None) -> ResearchState:
    ctx.events.emit("run_status", status="running", run_id=run_id, objective=objective, depth=depth)
    started = time.monotonic()
    try:
        state = await build_graph().ainvoke(
            {"run_id": run_id, "objective": objective, "depth": depth, "instructions": instructions},
            context=ctx, config={"run_name": "scout"})   # model calls carry the tracing (ctx.config())
    except Exception as error:
        ctx.events.emit("run_status", status="failed", seconds=round(time.monotonic() - started, 1),
                        error=f"{type(error).__name__}: {str(error)[:300]}")
        raise
    status = "completed" if ctx.store.report is not None else "failed"
    ctx.events.emit("run_status", status=status, seconds=round(time.monotonic() - started, 1),
                    errors=len(state.get("errors", [])))
    return state
