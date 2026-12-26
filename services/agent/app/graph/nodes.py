"""Graph nodes for step 1.2: plan, then research every question in parallel (TECH_SPEC §4.1, §4.3).

Code decides the flow; models decide only inside a node. A failing question agent marks its
question "insufficient" and records the error: one bad branch never fails the run.
"""
import time

from langchain_core.messages import AIMessage
from langgraph.runtime import Runtime
from langgraph.types import Send

from app.agent.evidence import check_findings
from app.agent.plan import PlanError, make_plan
from app.agent.tools import research_tools
from app.agent.worker import QuestionFindings, answer_now, build_question_agent
from app.core.config import DEPTH_LIMITS
from app.graph.context import ResearchContext
from app.graph.prompts import WORKER_TASK
from app.graph.state import QuestionTask, ResearchState, WorkerRun

EXTRA_TOOL_CALLS = 2          # room for calls the budget refuses, so the agent hears "used up" and answers


async def plan(state: ResearchState, runtime: Runtime[ResearchContext]) -> dict:
    if state.get("questions"):                          # an approved or user-edited plan: keep it
        return {"round": 0}
    ctx = runtime.context
    if ctx.planner is None:
        return {"errors": ["no planner model and no plan given"], "round": 0}
    try:
        result = await make_plan(ctx.planner, state["objective"], state["depth"], state.get("instructions"),
                                 config=ctx.trace or None)
    except PlanError as error:
        return {"errors": [f"plan: {error}"], "round": 0}
    ctx.store.plan = result
    return {"questions": result.questions, "plan_notes": result.notes, "round": 0}


def route_research(state: ResearchState) -> list[Send] | str:
    """Fan out: one research branch per pending question, all in parallel."""
    pending = [q for q in state.get("questions", []) if q.status == "pending"]
    if not pending:
        return "__end__"
    return [Send("research", QuestionTask(question=q, round=state.get("round", 0),
                                          questions_in_round=len(pending), objective=state["objective"],
                                          depth=state["depth"]))
            for q in pending]


async def research(task: QuestionTask, runtime: Runtime[ResearchContext]) -> dict:
    ctx, question, round_ = runtime.context, task["question"], task["round"]
    limits = DEPTH_LIMITS[task["depth"]]
    shares = ctx.round_budget(task["depth"], round_, task["questions_in_round"])
    budget = shares.for_question()
    tools = research_tools(ctx.search, ctx.reader, ctx.guard, ctx.log, budget)
    agent = build_question_agent(ctx.worker, tools, max_model_calls=limits.worker_model_calls,
                                 max_tool_calls=shares.search_share + shares.page_share + EXTRA_TOOL_CALLS,
                                 retry_delay=ctx.retry_delay)
    message = WORKER_TASK.format(id=question.id, question=question.question, why=question.why,
                                 expected_evidence=question.expected_evidence,
                                 queries="; ".join(question.queries), searches=shares.search_share,
                                 pages=shares.page_share, objective=task["objective"])
    run = WorkerRun(question_id=question.id, round=round_, status="error")
    started = time.monotonic()
    evidence_ids: list[str] = []
    async with ctx.slots:
        try:
            result = await agent.ainvoke({"messages": [("human", message)]}, config=ctx.trace or None)
            replies = [m for m in result["messages"] if isinstance(m, AIMessage)]
            usage = [m.usage_metadata or {} for m in replies]
            findings: QuestionFindings | None = result.get("structured_response")
            forced = findings is None                  # stopped by the call limit before answering
            if forced:
                findings = await answer_now(ctx.worker, message, result["messages"], config=ctx.trace or None)
                replies.append(AIMessage(content=""))  # count the extra call
            evidence = check_findings(findings, question.id, round_, ctx.log) if findings else []
            evidence_ids = ctx.store.add_evidence(evidence)
            verified = sum(e.verified for e in evidence)
            run = run.model_copy(update=dict(
                status="done" if verified else "insufficient", model_calls=len(replies),
                input_tokens=sum(u.get("input_tokens", 0) for u in usage),
                output_tokens=sum(u.get("output_tokens", 0) for u in usage),
                evidence=len(evidence), verified=verified, gaps=findings.gaps if findings else [],
                forced_answer=forced, error=None if findings else "no structured answer, even when forced"))
        except Exception as error:  # noqa: BLE001 - one failing branch must not fail the run
            run = run.model_copy(update={"error": f"{type(error).__name__}: {str(error)[:300]}"})
    run = run.model_copy(update=dict(searches=budget.searches_used, pages=budget.pages_used,
                                     budget_refusals=len(budget.refused),
                                     seconds=round(time.monotonic() - started, 1)))
    status = "done" if run.status == "done" else "insufficient"
    return {"questions": [question.model_copy(update={"status": status})],
            "evidence_ids": evidence_ids, "worker_runs": [run],
            "errors": [f"{question.id}: {run.error}"] if run.status == "error" else []}
