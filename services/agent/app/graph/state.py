"""Graph state (TECH_SPEC §4.2). Small on purpose: it is checkpointed after every step (Phase 3).

Page text and evidence live in the run store (Postgres from Phase 3); state holds their ids.
No model clients, keys or providers here: those come from the run context.
"""
import operator
from typing import Annotated, TypedDict

from pydantic import BaseModel

from app.agent.assess import AssessResult, Conflict, FollowUp
from app.agent.plan import ResearchQuestion
from app.agent.report import Quality
from app.core.config import Depth


def merge_questions(left: list[ResearchQuestion],
                    right: list[ResearchQuestion] | dict[str, list[ResearchQuestion]]) -> list[ResearchQuestion]:
    """Reducer: parallel agents each return their own question; merge by id, keeping plan order.

    {"replace": [...]} replaces the list instead: a plan the user edited in review (questions may be removed).
    A plain dict, so it survives being saved in a checkpoint exactly as it is.
    """
    if isinstance(right, dict):
        return list(right["replace"])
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
    review_plan: bool                                            # pause after planning for the user to review
    questions: Annotated[list[ResearchQuestion], merge_questions]
    plan_notes: list[str]
    round: int
    evidence_ids: Annotated[list[str], operator.add]
    worker_runs: Annotated[list[WorkerRun], operator.add]
    follow_ups: list[FollowUp]                                   # the next round's work; replaced each round
    conflicts: list[Conflict]                                    # replaced: the latest check sees all evidence
    assessments: Annotated[list[AssessResult], operator.add]     # one per round, for the activity view
    report_quality: Quality                                      # the report itself is in the run store
    errors: Annotated[list[str], operator.add]


class QuestionTask(TypedDict):
    """What the fan-out sends to each research branch."""
    question: ResearchQuestion
    round: int
    questions_in_round: int
    objective: str
    depth: Depth
    follow_up: FollowUp | None            # set in follow-up rounds
    known_claims: list[str]               # what this question already has, so the agent looks for new evidence
    evidence_start: int                   # numbering continues across rounds: q2-e4, q2-e5...
