"""The coverage check (TECH_SPEC §4.3, `assess`): which questions need more evidence, and what to search.

The model judges; code decides. The model's assessment is kept as written. Code then:
- keeps a follow-up only for a known question that isn't sufficient, one per question;
- treats a question with no verified evidence as missing, whatever the model said, and adds a follow-up
  for it (from the plan's queries) if the model proposed none;
- replaces a query that repeats an earlier follow-up with an untried planned query;
- caps follow-ups to the searches the round can afford, missing questions first;
- keeps a conflict only if it names at least two VERIFIED evidence items from different sources.
Whether another round happens at all (round limit, budget) is decided in the graph, in code.
"""
import re
from typing import Literal

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from pydantic import BaseModel, Field
from rapidfuzz import fuzz

from app.agent.evidence import Evidence
from app.agent.plan import ResearchQuestion
from app.graph.prompts import ASSESSOR_SYSTEM_PROMPT

CLAIM_CHARS = 300             # each evidence line shown to the assessor
REPEAT_SCORE = 85             # a follow-up query this close to an earlier one is a repeat


class QuestionCoverage(BaseModel):
    question_id: str
    coverage: Literal["sufficient", "partial", "missing"]
    follow_up_query: str = Field("", description="One web search for what is missing; empty if sufficient")
    looking_for: str = Field("", description="What the follow-up search should find")


class ConflictClaim(BaseModel):
    evidence_ids: list[str] = Field(description="Ids of the evidence items that disagree, like q1-e2")
    summary: str = Field(description="One sentence: what they disagree about")


class Assessment(BaseModel):
    questions: list[QuestionCoverage]
    conflicts: list[ConflictClaim] = []


class FollowUp(BaseModel):
    question_id: str
    query: str
    looking_for: str
    known_claims: list[str] = []          # filled by the graph: what the question already has
    evidence_start: int = 1               # filled by the graph: the next evidence number for the question


class Conflict(BaseModel):
    evidence_ids: list[str]
    summary: str


class AssessResult(BaseModel):
    round: int
    raw: Assessment                       # the model's assessment, exactly as written
    follow_ups: list[FollowUp]
    conflicts: list[Conflict]
    notes: list[str]                      # every change code made
    input_tokens: int = 0
    output_tokens: int = 0


def domain(url: str) -> str:
    return re.sub(r"^https?://(www\.)?", "", url).split("/", 1)[0]


def assessor_messages(objective: str, questions: list[ResearchQuestion], evidence: list[Evidence],
                      gaps: dict[str, list[str]], tried: dict[str, list[str]] | None = None) -> list[BaseMessage]:
    tried = tried or {}
    blocks = []
    for question in questions:
        items = [e for e in evidence if e.question_id == question.id and e.verified]
        lines = [f"- {e.id} [{domain(e.source_url)}] {e.claim[:CLAIM_CHARS]}" for e in items] or ["- (none)"]
        noted = "; ".join(gaps.get(question.id, [])) or "none noted"
        blocks.append(f"{question.id}: {question.question}\nVerified evidence:\n" + "\n".join(lines)
                      + f"\nGaps the research agent reported: {noted}"
                      + (f"\nFollow-up searches already tried: {'; '.join(tried[question.id])}"
                         if tried.get(question.id) else ""))
    brief = f"Objective: {objective}\n\n" + "\n\n".join(blocks)
    return [SystemMessage(ASSESSOR_SYSTEM_PROMPT), HumanMessage(brief)]


def is_repeat(query: str, tried: list[str]) -> bool:
    return any(fuzz.token_set_ratio(query.lower(), old.lower()) >= REPEAT_SCORE for old in tried)


def apply_assessment(assessment: Assessment, questions: list[ResearchQuestion], evidence: list[Evidence],
                     max_follow_ups: int, tried: dict[str, list[str]] | None = None,
                     ) -> tuple[list[FollowUp], list[Conflict], list[str]]:
    """`tried`: follow-up queries already run per question, so a round doesn't repeat the last one."""
    notes: list[str] = []
    tried = tried or {}
    by_question = {q.id: q for q in questions}
    has_evidence = {e.question_id for e in evidence if e.verified}
    candidates: dict[str, tuple[str, FollowUp]] = {}       # question id -> (coverage, follow-up)
    for item in assessment.questions:
        qid, coverage = item.question_id, item.coverage
        query = re.sub(r"\s+", " ", item.follow_up_query).strip()
        if qid not in by_question:
            notes.append(f"ignored a follow-up for unknown question {qid}")
            continue
        if qid in candidates:
            notes.append(f"{qid}: kept only the first follow-up")
            continue
        if qid not in has_evidence and coverage != "missing":
            notes.append(f"{qid}: marked {coverage}, but it has no verified evidence, so treated as missing")
            coverage = "missing"
        if coverage == "sufficient":
            continue
        if not query or is_repeat(query, tried.get(qid, [])):
            fallback = next((q for q in by_question[qid].queries if not is_repeat(q, tried.get(qid, []))), "")
            reason = "no query given" if not query else "repeats an earlier follow-up"
            if not fallback:
                notes.append(f"{qid}: {coverage}, {reason}, and no untried query is left")
                continue
            notes.append(f"{qid}: {reason}, so the plan's query is used")
            query = fallback
        candidates[qid] = (coverage, FollowUp(question_id=qid, query=query,
                                              looking_for=item.looking_for.strip() or "more evidence"))
    for question in questions:                 # questions with no evidence that the model didn't mention
        if question.id not in has_evidence and question.id not in candidates:
            query = next((q for q in question.queries if not is_repeat(q, tried.get(question.id, []))), "")
            if query:
                notes.append(f"{question.id}: no verified evidence and no follow-up proposed, so one was added")
                candidates[question.id] = ("missing", FollowUp(question_id=question.id, query=query,
                                                                looking_for="any evidence that answers it"))
    # Missing questions first: a question with nothing is worth more than a better answer to one with something.
    ordered = sorted(candidates.values(), key=lambda pair: pair[0] != "missing")
    follow_ups = [follow_up for _, follow_up in ordered]
    if len(follow_ups) > max_follow_ups:
        notes.append(f"kept {max_follow_ups} of {len(follow_ups)} follow-ups (search budget; missing first)")
        follow_ups = follow_ups[:max_follow_ups]

    by_id = {e.id: e for e in evidence}
    conflicts: list[Conflict] = []
    for number, item in enumerate(assessment.conflicts, start=1):
        items = [by_id[i] for i in dict.fromkeys(item.evidence_ids) if i in by_id and by_id[i].verified]
        if len(items) < 2 or len({e.source_url for e in items}) < 2:
            notes.append(f"dropped conflict {number}: needs two verified items from different sources")
            continue
        conflicts.append(Conflict(evidence_ids=[e.id for e in items], summary=item.summary.strip()))
    return follow_ups, conflicts, notes


async def make_assessment(model: BaseChatModel, round_: int, objective: str, questions: list[ResearchQuestion],
                          evidence: list[Evidence], gaps: dict[str, list[str]], max_follow_ups: int,
                          config: dict | None = None, tried: dict[str, list[str]] | None = None) -> AssessResult:
    structured = model.with_structured_output(Assessment, include_raw=True)
    out = await structured.ainvoke(assessor_messages(objective, questions, evidence, gaps, tried), config=config)
    if out["parsed"] is None:
        raise ValueError(f"assessment did not match the format ({out.get('parsing_error') or 'no data'})")
    meta = getattr(out["raw"], "usage_metadata", None) or {}
    follow_ups, conflicts, notes = apply_assessment(out["parsed"], questions, evidence, max_follow_ups, tried)
    return AssessResult(round=round_, raw=out["parsed"], follow_ups=follow_ups, conflicts=conflicts, notes=notes,
                        input_tokens=meta.get("input_tokens", 0), output_tokens=meta.get("output_tokens", 0))
