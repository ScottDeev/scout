"""The run's search and page budget, shared by question agents running in parallel (PRD §6).

Plan check (EXPERIMENTS 003) showed starting queries alone could spend the whole search budget. So:
- FOLLOWUP_SHARE of searches and pages is kept back for coverage follow-up rounds;
- in a round, each question may use at most its fair share (ceil(pool / questions)), so one agent
  can't starve the others, and all of them together can't spend more than the round's pool.

Enforced in the tools, in code: when a share is used up the tool says so and the agent must answer.
Agents run on one asyncio event loop, so plain counters are safe: there's no await between the
check and the increment.
"""
import math
from dataclasses import dataclass, field

from app.core.config import FOLLOWUP_SHARE, Limits


def reserve(total: int, extra_rounds: int) -> int:
    """How much of a total is kept for follow-up rounds."""
    return math.floor(total * FOLLOWUP_SHARE) if extra_rounds > 0 else 0


def first_round_searches(limits: Limits) -> int:
    return limits.searches - reserve(limits.searches, limits.extra_rounds)


@dataclass
class RunBudget:
    limits: Limits
    searches_used: int = 0
    pages_used: int = 0

    def round_pool(self, first_round: bool, rounds_left: int = 1) -> tuple[int, int]:
        """Searches and pages this round may spend. The first round leaves the reserve untouched; a
        follow-up round gets an even part of what is left, so a later round isn't left with nothing."""
        searches_left = self.limits.searches - self.searches_used
        pages_left = self.limits.pages - self.pages_used
        if first_round:
            searches_left -= reserve(self.limits.searches, self.limits.extra_rounds)
            pages_left -= reserve(self.limits.pages, self.limits.extra_rounds)
            return max(searches_left, 0), max(pages_left, 0)
        rounds_left = max(rounds_left, 1)
        return (math.ceil(max(searches_left, 0) / rounds_left), math.ceil(max(pages_left, 0) / rounds_left))

    def start_round(self, questions: int, first_round: bool, rounds_left: int = 1) -> "RoundBudget":
        searches, pages = self.round_pool(first_round, rounds_left)
        return RoundBudget(run=self, searches=searches, pages=pages,
                           search_share=math.ceil(searches / max(questions, 1)),
                           page_share=math.ceil(pages / max(questions, 1)))


@dataclass
class RoundBudget:
    run: RunBudget
    searches: int                 # this round's pool
    pages: int
    search_share: int             # most one question may use
    page_share: int
    searches_used: int = 0
    pages_used: int = 0

    def for_question(self) -> "QuestionBudget":
        return QuestionBudget(round=self)


@dataclass
class QuestionBudget:
    round: RoundBudget
    searches_used: int = 0
    pages_used: int = 0
    refused: list[str] = field(default_factory=list)

    def take_search(self) -> bool:
        r = self.round
        if self.searches_used >= r.search_share or r.searches_used >= r.searches:
            self.refused.append("search")
            return False
        self.searches_used += 1
        r.searches_used += 1
        r.run.searches_used += 1
        return True

    def take_page(self) -> bool:
        r = self.round
        if self.pages_used >= r.page_share or r.pages_used >= r.pages:
            self.refused.append("page")
            return False
        self.pages_used += 1
        r.pages_used += 1
        r.run.pages_used += 1
        return True
