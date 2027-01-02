"""Request and response shapes: the contract the frontend is built on (TECH_SPEC §10)."""
from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.core.config import Depth

MODEL_ID = r"^[A-Za-z0-9._:/\-]{1,80}$"


class CreateRun(BaseModel):
    objective: str = Field(min_length=10, max_length=500)
    depth: Depth = "quick"
    instructions: str | None = Field(default=None, max_length=1000)
    review_plan: bool = False             # pause after planning so the user can approve or edit the plan
    # Own-key runs only: other models than the provider's defaults (app/llm/policy.py OWN_KEY_MODELS).
    strong_model: str | None = Field(default=None, pattern=MODEL_ID)
    cheap_model: str | None = Field(default=None, pattern=MODEL_ID)

    @field_validator("objective", "instructions")
    @classmethod
    def strip(cls, value: str | None) -> str | None:
        return value.strip() if isinstance(value, str) else value


class Created(BaseModel):
    run_id: UUID
    status: str


class RunSummary(BaseModel):
    id: UUID
    objective: str
    depth: str
    mode: str
    status: str
    models: dict[str, Any] | None = None  # own-key runs: provider and models (never the key)
    created_at: datetime
    finished_at: datetime | None


class RunList(BaseModel):
    runs: list[RunSummary]
    next_before: datetime | None = None   # pass as ?before= for the next page


class QuestionOut(BaseModel):
    id: str
    position: int
    text: str
    rationale: str | None
    status: str


class RunDetail(RunSummary):
    instructions: str | None
    stage: str | None
    review_plan: bool
    limits: dict[str, Any]
    usage: dict[str, Any]
    error: dict[str, Any] | None
    started_at: datetime | None
    questions: list[QuestionOut]
    counts: dict[str, int]
    has_report: bool


class SourceOut(BaseModel):
    id: UUID
    question_id: str | None
    url: str
    domain: str
    title: str | None
    status: str
    failure_reason: str | None
    fetched_via: str | None
    retrieved_at: datetime
    char_count: int


class EvidenceOut(BaseModel):
    id: str
    question_id: str
    round: int
    claim: str
    quote: str
    source_url: str
    verdict: str


class ConflictOut(BaseModel):
    summary: str
    evidence_ids: list[str]


class EvidenceList(BaseModel):
    evidence: list[EvidenceOut]
    conflicts: list[ConflictOut]


class ReportOut(BaseModel):
    markdown: str
    citations: list[dict[str, Any]]
    quality: dict[str, Any]
    created_at: datetime


class CancelOut(BaseModel):
    status: str


class EditedQuestion(BaseModel):
    question: str = Field(min_length=10, max_length=300)
    why: str = Field(default="", max_length=300)
    queries: list[str] = Field(min_length=1, max_length=2)
    expected_evidence: str = Field(default="", max_length=300)


class PlanDecision(BaseModel):
    """Approve the plan as it is, or replace it with an edited list of questions."""
    approve: bool = False
    questions: list[EditedQuestion] | None = Field(default=None, min_length=1)


class Usage(BaseModel):
    runs_today: int
    runs_per_day: int
    remaining: int
    resets_at: datetime


class Capacity(BaseModel):
    free_runs_left_today: int
    search_credits_left: int
    awake: bool = True
