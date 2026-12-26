"""The research graph. Step 1.2: START → plan → research (one branch per question, in parallel) → END.

The coverage check, writer and verifier are added in steps 1.3 and 1.4.
"""
from langgraph.graph import END, START, StateGraph

from app.graph.context import ResearchContext
from app.graph.nodes import plan, research, route_research
from app.graph.state import ResearchState


def build_graph():
    graph = StateGraph(ResearchState, context_schema=ResearchContext)
    graph.add_node("plan", plan)
    graph.add_node("research", research)
    graph.add_edge(START, "plan")
    graph.add_conditional_edges("plan", route_research, ["research", END])
    graph.add_edge("research", END)
    return graph.compile(name="scout")
