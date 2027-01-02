"""Run Scout once: the single entry point for the terminal command, and for the runner (Phase 3).

Emits run_status around the graph, so a viewer knows when a run starts and how it ended.
"""
import time

from langgraph.checkpoint.base import BaseCheckpointSaver

from app.core.config import Depth
from app.graph.build import build_graph
from app.graph.context import ResearchContext
from app.graph.state import ResearchState


async def run_research(objective: str, depth: Depth, ctx: ResearchContext, *, run_id: str,
                       instructions: str | None = None, checkpointer: BaseCheckpointSaver | None = None,
                       resume: bool = False) -> ResearchState:
    """Run the graph. With a checkpointer, every step is saved under thread_id = run_id, and `resume=True`
    continues from the last saved step instead of starting again (the inputs are already in the checkpoint)."""
    config: dict = {"run_name": "scout"}          # model calls carry the tracing (ctx.config())
    if checkpointer is not None:
        config["configurable"] = {"thread_id": run_id}
    inputs = None if resume else {"run_id": run_id, "objective": objective, "depth": depth,
                                  "instructions": instructions}
    ctx.events.emit("run_status", status="running", run_id=run_id, objective=objective, depth=depth,
                    resumed=resume)
    started = time.monotonic()
    try:
        state = await build_graph(checkpointer).ainvoke(inputs, context=ctx, config=config)
    except Exception as error:
        message = f"{type(error).__name__}: {str(error)[:300]}"
        ctx.events.emit("run_status", status="failed", seconds=round(time.monotonic() - started, 1), error=message)
        if ctx.persist is not None:
            await ctx.persist.finish(ctx, "failed", {"reason": "exception", "message": message})
        raise
    status = "completed" if ctx.store.report is not None else "failed"
    ctx.events.emit("run_status", status=status, seconds=round(time.monotonic() - started, 1),
                    errors=len(state.get("errors", [])))
    if ctx.persist is not None:
        await ctx.persist.finish(ctx, status, None if status == "completed" else
                                 {"reason": "no_report", "errors": state.get("errors", [])[:5]})
    return state
