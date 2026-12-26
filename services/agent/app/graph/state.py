"""Graph state (TECH_SPEC §4.2). Small on purpose: it is checkpointed after every step (Phase 3).

Page text and evidence live in the run store (Postgres from Phase 3); state holds their ids.
No model clients, keys or providers here: those come from the run context.
"""
import operator
from typing import Annotated, TypedDict

from pydantic import BaseModel

from app.agent.plan import ResearchQuestion
from app.core.config import Depth


def merge_questions(left: list[ResearchQuestion], right: list[ResearchQuestion]) -> list[ResearchQuestion]:
    """Reducer: parallel agents each return their own question; merge by id, keeping plan order."""
    merged = {q.id: q for q in left}
    for question in right:
        merged[question.id] = question
    return list(merged.values())


class WorkerRun(BaseModel):
    """What one question agent did: enough for the activity view and the evals, no page text."""
    question_id: str
    round: int
    status: str                       # done | insufficient | error
    model_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    searches: int = 0
    pages: int = 0
    budget_refusals: int = 0
    forced_answer: bool = False       # the call limit stopped it, and one extra call made it answer
    evidence: int = 0
    verified: int = 0
    seconds: float = 0.0
    gaps: list[str] = []
    error: str | None = None


class ResearchState(TypedDict, total=False):
    run_id: str
    objective: str
    instructions: str | None
    depth: Depth
    questions: Annotated[list[ResearchQuestion], merge_questions]
    plan_notes: list[str]
    round: int
    evidence_ids: Annotated[list[str], operator.add]
    worker_runs: Annotated[list[WorkerRun], operator.add]
    errors: Annotated[list[str], operator.add]


class QuestionTask(TypedDict):
    """What the fan-out sends to each research branch."""
    question: ResearchQuestion
    round: int
    questions_in_round: int
    objective: str
    depth: Depth
