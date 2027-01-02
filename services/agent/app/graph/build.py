"""The research graph (TECH_SPEC §4.1):

    START → plan → review → research ×N (parallel) → assess ─┬─ follow-ups? → research ×M → assess → ...
                                                     └─ no more → write → verify → END

The loop is bounded in code: the depth's round limit and the search budget. `write` is the one model
call that drafts the report; `verify` is code that checks every citation.
"""
import functools
import time

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime

from app.graph.context import ResearchContext
from app.graph.nodes import assess, plan, research, review, route_follow_ups, route_research, verify, write
from app.graph.state import ResearchState


def with_events(name: str, node):
    """Emit node_started and node_finished around a node. A research branch also names its question.

    With a persister (the service, not evals), the node's results are saved to Postgres at the end of the node,
    before LangGraph checkpoints the step: so whatever a checkpoint refers to is already in the database.
    """
    @functools.wraps(node)
    async def wrapped(state, runtime: Runtime[ResearchContext]):
        ctx = runtime.context
        labels = {"question_id": state["question"].id, "round": state["round"]} if "question" in state else {}
        if ctx.persist is not None:
            await ctx.persist.node_started(ctx, name)
        ctx.events.emit("node_started", node=name, **labels)
        started = time.monotonic()
        update = await node(state, runtime)
        ctx.events.emit("node_finished", node=name, seconds=round(time.monotonic() - started, 2), **labels)
        if ctx.persist is not None:
            await ctx.persist.node_finished(ctx, name, update or {})
        return update
    return wrapped


def build_graph(checkpointer: BaseCheckpointSaver | None = None):
    """With a checkpointer, state is saved after every step under thread_id = the run id (TECH_SPEC §8)."""
    graph = StateGraph(ResearchState, context_schema=ResearchContext)
    graph.add_node("plan", with_events("plan", plan))
    graph.add_node("review", with_events("review", review))
    graph.add_node("research", with_events("research", research))
    graph.add_node("assess", with_events("assess", assess))
    graph.add_node("write", with_events("write", write))
    graph.add_node("verify", with_events("verify", verify))
    graph.add_edge(START, "plan")
    graph.add_edge("plan", "review")                  # a no-op unless the run asked for plan review
    graph.add_conditional_edges("review", route_research, ["research", "write", END])
    graph.add_edge("research", "assess")
    graph.add_conditional_edges("assess", route_follow_ups, ["research", "write"])
    graph.add_edge("write", "verify")
    graph.add_edge("verify", END)
    return graph.compile(name="scout", checkpointer=checkpointer)
