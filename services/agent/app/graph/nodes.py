"""Graph nodes: plan, research every question in parallel, assess coverage, follow up, write, verify
(TECH_SPEC §4.1, §4.3).

Code decides the flow; models decide only inside a node. A failing question agent marks its
question "insufficient" and records the error: one bad branch never fails the run.
"""
import math
import time

from langchain_core.messages import AIMessage
from langgraph.runtime import Runtime
from langgraph.types import Send, interrupt

from app.agent.assess import make_assessment
from app.agent.evidence import check_findings
from app.agent.plan import Plan, PlanError, PlannedQuestion, apply_limits, make_plan
from app.agent.report import RunFacts, build_report, write_draft
from app.agent.tools import research_tools
from app.agent.worker import QuestionFindings, answer_now, build_question_agent
from app.core.config import DEPTH_LIMITS
from app.graph.context import ResearchContext
from app.graph.prompts import WORKER_FOLLOW_UP, WORKER_TASK
from app.graph.state import QuestionTask, ResearchState, WorkerRun
from app.llm.fallback import call_with_fallback

EXTRA_TOOL_CALLS = 2          # room for calls the budget refuses, so the agent hears "used up" and answers


async def plan(state: ResearchState, runtime: Runtime[ResearchContext]) -> dict:
    if state.get("questions"):                          # an approved or user-edited plan: keep it
        return {"round": 0}
    ctx = runtime.context
    if ctx.planner is None:
        return {"errors": ["no planner model and no plan given"], "round": 0}
    try:
        result = await call_with_fallback(
            lambda model: make_plan(model, state["objective"], state["depth"], state.get("instructions"),
                                    config=ctx.config()),
            ctx.planner, ctx.fallbacks.get("planner"), breakers=ctx.breakers, delay=ctx.retry_delay)
    except PlanError as error:
        ctx.events.emit("error", where="plan", message=str(error)[:300])
        return {"errors": [f"plan: {error}"], "round": 0}
    ctx.store.plan = result
    ctx.events.emit("plan_ready", questions=[{"id": q.id, "question": q.question} for q in result.questions],
                    notes=result.notes)
    return {"questions": result.questions, "plan_notes": result.notes, "round": 0}


async def review(state: ResearchState, runtime: Runtime[ResearchContext]) -> dict:
    """Plan review (PRD §4.2): pause so the user can approve or edit the plan, then continue.

    interrupt() saves the run at this point and ends the invocation; the run resumes here with the user's
    decision (run_research(..., resume_value=...)). LangGraph reruns this node from the top on resume, so
    nothing before interrupt() may have side effects. The edited plan goes through the same apply_limits()
    as the model's plan: a person's edit can't exceed the depth's limits either.
    """
    if not state.get("review_plan") or not state.get("questions"):
        return {}
    decision = interrupt({"questions": [q.model_dump(mode="json") for q in state["questions"]]})
    if not decision or decision.get("approve"):
        return {}
    edited = Plan(questions=[PlannedQuestion(**q) for q in decision["questions"]])
    questions, notes = apply_limits(edited, DEPTH_LIMITS[state["depth"]])
    return {"questions": {"replace": questions},
            "plan_notes": [*state.get("plan_notes", []), "edited by the user", *notes]}


def route_research(state: ResearchState) -> list[Send] | str:
    """Fan out: one research branch per pending question, all in parallel."""
    questions = state.get("questions", [])
    if not questions:                                   # the plan failed: nothing to research or report
        return "__end__"
    pending = [q for q in questions if q.status == "pending"]
    if not pending:
        return "write"
    return [Send("research", QuestionTask(question=q, round=0, questions_in_round=len(pending),
                                          objective=state["objective"], depth=state["depth"], follow_up=None,
                                          known_claims=[], evidence_start=1))
            for q in pending]


def route_follow_ups(state: ResearchState) -> list[Send] | str:
    """Another round only if the coverage check asked for one and code allowed it (see `assess`)."""
    follow_ups = state.get("follow_ups") or []
    if not follow_ups:
        return "write"
    questions = {q.id: q for q in state["questions"]}
    return [Send("research", QuestionTask(question=questions[f.question_id], round=state["round"],
                                          questions_in_round=len(follow_ups), objective=state["objective"],
                                          depth=state["depth"], follow_up=f, known_claims=f.known_claims,
                                          evidence_start=f.evidence_start))
            for f in follow_ups]


async def assess(state: ResearchState, runtime: Runtime[ResearchContext]) -> dict:
    """Coverage check after every round. Code decides whether a follow-up round can happen:
    rounds left under the depth limit, and searches left in the budget."""
    ctx, depth, round_ = runtime.context, state["depth"], state.get("round", 0)
    if ctx.assessor is None:
        return {"follow_ups": []}
    limits, budget = DEPTH_LIMITS[depth], ctx.run_budget(depth)
    rounds_left = limits.extra_rounds - round_
    searches_left = limits.searches - budget.searches_used
    max_follow_ups = math.ceil(searches_left / rounds_left) if rounds_left > 0 and searches_left > 0 else 0
    evidence = [ctx.store.evidence[i] for i in state.get("evidence_ids", [])]
    gaps: dict[str, list[str]] = {}
    for run in state.get("worker_runs", []):
        gaps[run.question_id] = run.gaps                           # the latest round's gaps win
    tried: dict[str, list[str]] = {}
    for earlier in state.get("assessments", []):
        for item in earlier.follow_ups:
            tried.setdefault(item.question_id, []).append(item.query)
    try:
        result = await call_with_fallback(
            lambda model: make_assessment(model, round_, state["objective"], state["questions"], evidence,
                                          gaps, max_follow_ups, config=ctx.config(), tried=tried),
            ctx.assessor, ctx.fallbacks.get("assessor"), breakers=ctx.breakers, delay=ctx.retry_delay)
    except Exception as error:  # noqa: BLE001 - a failed check ends research; it doesn't fail the run
        message = f"assess round {round_}: {type(error).__name__}: {str(error)[:200]}"
        ctx.events.emit("error", where="assess", message=message)
        return {"follow_ups": [], "errors": [message]}
    follow_ups = []
    for item in result.follow_ups:
        mine = [e for e in evidence if e.question_id == item.question_id]
        follow_ups.append(item.model_copy(update={
            "known_claims": [e.claim for e in mine if e.verified], "evidence_start": len(mine) + 1}))
    result = result.model_copy(update={"follow_ups": follow_ups})
    ctx.events.emit("assessment", round=round_,
                    coverage={item.question_id: item.coverage for item in result.raw.questions},
                    follow_ups=[{"question_id": f.question_id, "query": f.query} for f in follow_ups],
                    notes=result.notes)
    for conflict in result.conflicts:
        ctx.events.emit("conflict_found", evidence_ids=conflict.evidence_ids, summary=conflict.summary)
    update = {"follow_ups": follow_ups, "conflicts": result.conflicts, "assessments": [result]}
    if follow_ups:
        update["round"] = round_ + 1
        ctx.events.emit("round_started", round=round_ + 1, questions=[f.question_id for f in follow_ups])
    return update


async def research(task: QuestionTask, runtime: Runtime[ResearchContext]) -> dict:
    ctx, question, round_ = runtime.context, task["question"], task["round"]
    limits = DEPTH_LIMITS[task["depth"]]
    shares = ctx.round_budget(task["depth"], round_, task["questions_in_round"])
    budget = shares.for_question()
    tools = research_tools(ctx.search, ctx.reader, ctx.guard, ctx.log, budget,
                           emit=lambda type_, **payload: ctx.events.emit(type_, question_id=question.id,
                                                                         round=round_, **payload))
    agent = build_question_agent(ctx.worker, tools, max_model_calls=limits.worker_model_calls,
                                 max_tool_calls=shares.search_share + shares.page_share + EXTRA_TOOL_CALLS,
                                 retry_delay=ctx.retry_delay, fallback=ctx.fallbacks.get("worker"),
                                 breakers=ctx.breakers)
    message = WORKER_TASK.format(id=question.id, question=question.question, why=question.why,
                                 expected_evidence=question.expected_evidence,
                                 queries="; ".join(question.queries), searches=shares.search_share,
                                 pages=shares.page_share, objective=task["objective"])
    if follow_up := task.get("follow_up"):
        known = "\n".join(f"- {claim}" for claim in task.get("known_claims", [])) or "- nothing verified yet"
        message += WORKER_FOLLOW_UP.format(known=known, looking_for=follow_up.looking_for, query=follow_up.query)
    run = WorkerRun(question_id=question.id, round=round_, status="error")
    started = time.monotonic()
    evidence_ids: list[str] = []
    async with ctx.slots:
        try:
            result = await agent.ainvoke({"messages": [("human", message)]}, config=ctx.config())
            replies = [m for m in result["messages"] if isinstance(m, AIMessage)]
            usage = [m.usage_metadata or {} for m in replies]
            findings: QuestionFindings | None = result.get("structured_response")
            forced = findings is None                  # stopped by the call limit before answering
            if forced:
                findings = await call_with_fallback(
                    lambda model: answer_now(model, message, result["messages"], config=ctx.config()),
                    ctx.worker, ctx.fallbacks.get("worker"), breakers=ctx.breakers, delay=ctx.retry_delay)
                replies.append(AIMessage(content=""))  # count the extra call
            evidence = (check_findings(findings, question.id, round_, ctx.log, start=task.get("evidence_start", 1))
                        if findings else [])
            evidence_ids = ctx.store.add_evidence(evidence)
            for item in evidence:
                ctx.events.emit("evidence_added", id=item.id, question_id=item.question_id, round=item.round,
                                claim=item.claim, quote=item.quote, source_url=item.source_url,
                                verdict=item.verdict)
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
    status = "done" if run.status == "done" or question.status == "done" else "insufficient"   # never downgraded
    if run.status == "error":
        ctx.events.emit("error", where="research", question_id=question.id, message=run.error)
    return {"questions": [question.model_copy(update={"status": status})],
            "evidence_ids": evidence_ids, "worker_runs": [run],
            "errors": [f"{question.id}: {run.error}"] if run.status == "error" else []}


def run_facts(state: ResearchState, ctx: ResearchContext) -> RunFacts:
    runs = state.get("worker_runs", [])
    return RunFacts(objective=state["objective"], questions=state.get("questions", []),
                    evidence=[ctx.store.evidence[i] for i in state.get("evidence_ids", [])],
                    conflicts=state.get("conflicts") or [], rounds=max((r.round for r in runs), default=0) + 1,
                    searches=ctx.budget.searches_used if ctx.budget else 0,
                    pages=ctx.budget.pages_used if ctx.budget else 0)


async def write(state: ResearchState, runtime: Runtime[ResearchContext]) -> dict:
    """The writer drafts from verified evidence only. A failure is recorded; the run still ends cleanly."""
    ctx = runtime.context
    if ctx.writer is None:
        return {}
    facts = run_facts(state, ctx)
    try:
        ctx.store.draft = await call_with_fallback(
            lambda model: write_draft(model, facts, config=ctx.config(),
                                      on_start=lambda attempt: ctx.events.emit("report_started", attempt=attempt),
                                      on_text=lambda text: ctx.events.emit("report_delta", text=text)),
            ctx.writer, ctx.fallbacks.get("writer"), breakers=ctx.breakers, delay=ctx.retry_delay)
    except Exception as error:  # noqa: BLE001 - research results are kept even if the report fails
        message = f"write: {type(error).__name__}: {str(error)[:200]}"
        ctx.events.emit("error", where="write", message=message)
        return {"errors": [message]}
    return {}


async def verify(state: ResearchState, runtime: Runtime[ResearchContext]) -> dict:
    """Code checks every citation and assembles the report. No model call."""
    ctx = runtime.context
    if ctx.store.draft is None:
        return {}
    report = ctx.store.report = build_report(ctx.store.draft, run_facts(state, ctx))
    ctx.events.emit("report_ready", written_by=report.draft.written_by, citations=len(report.citations),
                    words=len(report.draft.text.split()))
    ctx.events.emit("quality", **report.quality.model_dump())
    return {"report_quality": report.quality}
