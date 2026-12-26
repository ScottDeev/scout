"""Evidence: a worker's findings after code has checked every quote (TECH_SPEC §4.5).

The worker's output is kept exactly as written. Code adds the verdict next to it: was the source page
read in this run, and is the quote really in it? Unverified items are flagged, never dropped or
patched, so the UI and evals can show them; only verified evidence goes to the report writer.
"""
from typing import Literal

from pydantic import BaseModel

from app.agent.tools import ResearchLog
from app.agent.worker import QuestionFindings
from app.tools.quotes import verify_quote
from app.tools.urls import canonicalize

Verdict = Literal["verified", "quote_not_found", "page_not_read"]


class Evidence(BaseModel):
    id: str                       # "q2-e3": unique without coordination between parallel agents
    question_id: str
    round: int
    claim: str
    source_url: str
    quote: str
    verdict: Verdict
    match: str | None = None      # "exact" | "fuzzy" when verified
    score: float | None = None

    @property
    def verified(self) -> bool:
        return self.verdict == "verified"


def check_findings(findings: QuestionFindings, question_id: str, round_: int, log: ResearchLog,
                   start: int = 1) -> list[Evidence]:
    items = []
    for number, item in enumerate(findings.findings, start=start):
        page = log.page(item.source_url)
        if page is None:
            verdict, match = "page_not_read", None
        else:
            match = verify_quote(item.quote, page.text)
            verdict = "verified" if match.verified else "quote_not_found"
        items.append(Evidence(
            id=f"{question_id}-e{number}", question_id=question_id, round=round_, claim=item.claim,
            source_url=canonicalize(item.source_url), quote=item.quote, verdict=verdict,
            match=match.method if match and match.verified else None,
            score=round(match.score, 1) if match else None))
    return items
