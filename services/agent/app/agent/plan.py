"""The plan step (TECH_SPEC §4.3): one planner call turns the objective into research questions.

The model proposes; code disposes. The model's plan is kept exactly as written (`raw`), and code then
applies the depth limits: it drops empty and near-duplicate questions, caps the number of questions and
starting queries, and records every change it made in `notes`, so nothing is silently rewritten.
"""
import re
from typing import Literal

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from pydantic import BaseModel, Field
from rapidfuzz import fuzz

from app.agent.budget import first_round_searches
from app.core.config import DEPTH_LIMITS, QUERIES_PER_QUESTION, Depth, Limits
from app.graph.prompts import PLANNER_SYSTEM_PROMPT

MAX_ATTEMPTS = 2              # one retry when the answer is unusable: Flash allows only 20 calls a day
DUPLICATE_SCORE = 90          # rapidfuzz token_set_ratio at or above this = the same question
MAX_QUESTION_CHARS = 400


# What the model fills in. Kept loose on purpose: a strict schema makes a whole plan fail
# for one long question, while code can repair or drop just that question and say so.
class PlannedQuestion(BaseModel):
    question: str = Field(description="One specific research question")
    why: str = Field(description="One sentence: how this question serves the objective")
    queries: list[str] = Field(description="1-2 short web search queries")
    expected_evidence: str = Field(description="The kind of source or data that would answer it")


class Plan(BaseModel):
    questions: list[PlannedQuestion]


# What the rest of the graph uses.
class ResearchQuestion(BaseModel):
    id: str                                   # q1, q2, ... stable ids for events, evidence and the UI
    question: str
    why: str
    queries: list[str]
    expected_evidence: str
    status: Literal["pending", "researching", "done", "insufficient"] = "pending"


class PlanResult(BaseModel):
    questions: list[ResearchQuestion]
    notes: list[str]                          # every change code made to the model's plan
    raw: Plan                                 # the model's plan, exactly as written
    attempts: int
    input_tokens: int = 0
    output_tokens: int = 0


class PlanError(RuntimeError):
    """The planner gave no usable plan within MAX_ATTEMPTS."""


def clean(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def is_duplicate(question: str, kept: list[str]) -> bool:
    return any(fuzz.token_set_ratio(question.lower(), other.lower()) >= DUPLICATE_SCORE for other in kept)


def apply_limits(plan: Plan, limits: Limits) -> tuple[list[ResearchQuestion], list[str]]:
    """Enforce the depth limits in code. Returns the usable questions and a note for each change."""
    notes: list[str] = []
    kept: list[PlannedQuestion] = []
    for number, item in enumerate(plan.questions, start=1):
        question = clean(item.question)
        if not question:
            notes.append(f"dropped question {number}: empty")
        elif len(question) > MAX_QUESTION_CHARS:
            notes.append(f"dropped question {number}: longer than {MAX_QUESTION_CHARS} characters")
        elif is_duplicate(question, [clean(k.question) for k in kept]):
            notes.append(f"dropped question {number}: duplicate of an earlier question")
        else:
            kept.append(item)
    if len(kept) > limits.questions:
        notes.append(f"kept the first {limits.questions} of {len(kept)} questions (depth limit)")
        kept = kept[:limits.questions]

    query_lists: list[list[str]] = []
    for number, item in enumerate(kept, start=1):
        queries: list[str] = []
        for query in map(clean, item.queries):
            if query and query.lower() not in {q.lower() for q in queries}:
                queries.append(query)
        if not queries:
            queries = [clean(item.question)]
            notes.append(f"q{number}: no search queries, so the question itself is the query")
        if len(queries) > QUERIES_PER_QUESTION:
            notes.append(f"q{number}: kept {QUERIES_PER_QUESTION} of {len(queries)} queries")
            queries = queries[:QUERIES_PER_QUESTION]
        query_lists.append(queries)

    # Starting queries must fit the first round's search budget (the rest is kept for follow-ups,
    # EXPERIMENTS 003). Trim round-robin: every question keeps its first query before any keeps a second.
    budget, total = first_round_searches(limits), sum(map(len, query_lists))
    if total > budget:
        allowed = [0] * len(query_lists)
        left = budget
        for depth in range(QUERIES_PER_QUESTION):
            for index, queries in enumerate(query_lists):
                if left and len(queries) > depth:
                    allowed[index] += 1
                    left -= 1
        query_lists = [queries[:n] for queries, n in zip(query_lists, allowed, strict=True)]
        notes.append(f"kept {budget} of {total} starting queries (first-round search budget)")

    questions = [
        ResearchQuestion(id=f"q{number}", question=clean(item.question), why=clean(item.why),
                         queries=queries, expected_evidence=clean(item.expected_evidence))
        for number, (item, queries) in enumerate(zip(kept, query_lists, strict=True), start=1)
        if queries                                    # a question with no query left can't be researched
    ]
    return questions, notes


def planner_messages(objective: str, depth: Depth, instructions: str | None = None) -> list[BaseMessage]:
    system = PLANNER_SYSTEM_PROMPT.format(max_questions=DEPTH_LIMITS[depth].questions,
                                          queries_per_question=QUERIES_PER_QUESTION)
    brief = f"Objective: {clean(objective)}"
    if instructions and clean(instructions):
        brief += f"\n\nInstructions from the user: {clean(instructions)}"
    return [SystemMessage(system), HumanMessage(brief)]


def usage(raw: object) -> tuple[int, int]:
    meta = getattr(raw, "usage_metadata", None) or {}
    return meta.get("input_tokens", 0), meta.get("output_tokens", 0)


async def make_plan(model: BaseChatModel, objective: str, depth: Depth, instructions: str | None = None,
                    config: dict | None = None) -> PlanResult:
    """One planner call, plus one retry with the error shown to the model if the answer is unusable."""
    limits = DEPTH_LIMITS[depth]
    structured = model.with_structured_output(Plan, include_raw=True)
    messages = planner_messages(objective, depth, instructions)
    tokens_in = tokens_out = 0
    problem = "no answer"
    for attempt in range(1, MAX_ATTEMPTS + 1):
        out = await structured.ainvoke(messages, config=config)
        raw, plan = out["raw"], out["parsed"]
        spent_in, spent_out = usage(raw)
        tokens_in, tokens_out = tokens_in + spent_in, tokens_out + spent_out
        if plan is None:
            problem = f"the answer did not match the plan format ({out.get('parsing_error') or 'no data'})"
        else:
            questions, notes = apply_limits(plan, limits)
            if questions:
                if attempt > 1:
                    notes.insert(0, f"first answer unusable: {problem}")
                return PlanResult(questions=questions, notes=notes, raw=plan, attempts=attempt,
                                  input_tokens=tokens_in, output_tokens=tokens_out)
            problem = "the plan had no usable questions"
        # The failed answer is described, not replayed: replaying a broken tool call can itself be rejected.
        messages = [*planner_messages(objective, depth, instructions), HumanMessage(
            f"Your previous answer could not be used: {str(problem)[:300]}. Reply again with the plan in "
            "the required format.")]
    raise PlanError(f"no usable plan after {MAX_ATTEMPTS} attempts: {problem}")
