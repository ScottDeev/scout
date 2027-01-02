"""Run Scout once: the single entry point for the terminal command, and for the runner (Phase 3).

Emits run_status around the graph, so a viewer knows when a run starts and how it ended.
"""
import time

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.types import Command

from app.core.config import Depth
from app.core.redact import error_text
from app.graph.build import build_graph
from app.graph.context import ResearchContext
from app.graph.state import ResearchState


async def run_research(objective: str, depth: Depth, ctx: ResearchContext, *, run_id: str,
                       instructions: str | None = None, checkpointer: BaseCheckpointSaver | None = None,
                       resume: bool = False, review_plan: bool = False,
                       resume_value: dict | None = None) -> ResearchState:
    """Run the graph. With a checkpointer, every step is saved under thread_id = run_id, and `resume=True`
    continues from the last saved step instead of starting again (the inputs are already in the checkpoint).

    A run paused for plan review ends this call with status awaiting_review; it resumes with the user's
    decision as `resume_value`."""
    config: dict = {"run_name": "scout"}          # model calls carry the tracing (ctx.config())
    if checkpointer is not None:
        config["configurable"] = {"thread_id": run_id}
    graph = build_graph(checkpointer)
    inputs: dict | Command | None = {"run_id": run_id, "objective": objective, "depth": depth,
                                     "instructions": instructions, "review_plan": review_plan}
    if resume:
        inputs = None
        if (await graph.aget_state(config)).interrupts:      # paused for review: continue with the decision
            if resume_value is None:
                raise ValueError("this run is waiting for plan review")
            inputs = Command(resume=resume_value)
    ctx.events.emit("run_status", status="running", run_id=run_id, objective=objective, depth=depth,
                    resumed=resume)
    started = time.monotonic()
    try:
        state = await graph.ainvoke(inputs, context=ctx, config=config)
    except Exception as error:
        message = error_text(error)
        ctx.events.emit("run_status", status="failed", seconds=round(time.monotonic() - started, 1), error=message)
        if ctx.persist is not None:
            await ctx.persist.finish(ctx, "failed", {"reason": "exception", "message": message})
        raise
    if state.get("__interrupt__"):
        ctx.events.emit("plan_review_requested", questions=[{"id": q.id, "question": q.question}
                                                            for q in state.get("questions", [])])
        if ctx.persist is not None:
            await ctx.persist.pause(ctx)
        return state
    status = "completed" if ctx.store.report is not None else "failed"
    ctx.events.emit("run_status", status=status, seconds=round(time.monotonic() - started, 1),
                    errors=len(state.get("errors", [])))
    if ctx.persist is not None:
        await ctx.persist.finish(ctx, status, None if status == "completed" else
                                 {"reason": "no_report", "errors": state.get("errors", [])[:5]})
    return state
