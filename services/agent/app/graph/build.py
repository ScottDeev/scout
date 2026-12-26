"""The research graph (TECH_SPEC §4.1), so far:

    START → plan → research ×N (parallel) → assess ─┬─ follow-ups? → research ×M → assess → ...
                                                     └─ no more → END

The loop is bounded in code: the depth's round limit and the search budget. The writer and the
citation verifier come in step 1.4.
"""
from langgraph.graph import END, START, StateGraph

from app.graph.context import ResearchContext
from app.graph.nodes import assess, plan, research, route_follow_ups, route_research
from app.graph.state import ResearchState


def build_graph():
    graph = StateGraph(ResearchState, context_schema=ResearchContext)
    graph.add_node("plan", plan)
    graph.add_node("research", research)
    graph.add_node("assess", assess)
    graph.add_edge(START, "plan")
    graph.add_conditional_edges("plan", route_research, ["research", END])
    graph.add_edge("research", "assess")
    graph.add_conditional_edges("assess", route_follow_ups, ["research", END])
    return graph.compile(name="scout")
