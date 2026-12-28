"""The research graph (TECH_SPEC §4.1):

    START → plan → research ×N (parallel) → assess ─┬─ follow-ups? → research ×M → assess → ...
                                                     └─ no more → write → verify → END

The loop is bounded in code: the depth's round limit and the search budget. `write` is the one model
call that drafts the report; `verify` is code that checks every citation.
"""
from langgraph.graph import END, START, StateGraph

from app.graph.context import ResearchContext
from app.graph.nodes import assess, plan, research, route_follow_ups, route_research, verify, write
from app.graph.state import ResearchState


def build_graph():
    graph = StateGraph(ResearchState, context_schema=ResearchContext)
    graph.add_node("plan", plan)
    graph.add_node("research", research)
    graph.add_node("assess", assess)
    graph.add_node("write", write)
    graph.add_node("verify", verify)
    graph.add_edge(START, "plan")
    graph.add_conditional_edges("plan", route_research, ["research", "write", END])
    graph.add_edge("research", "assess")
    graph.add_conditional_edges("assess", route_follow_ups, ["research", "write"])
    graph.add_edge("write", "verify")
    graph.add_edge("verify", END)
    return graph.compile(name="scout")
