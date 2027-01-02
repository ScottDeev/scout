"""The run context: everything a run needs that must NOT go into state or checkpoints.

Model clients (they may hold a user's own key), providers, the shared URL allow-list, the page log,
the budget and the store. Passed to the graph as `context=` and read in nodes via `runtime.context`.
"""
import asyncio
from dataclasses import dataclass, field
from typing import Any

from langchain_core.language_models import BaseChatModel

from app.agent.budget import RoundBudget, RunBudget
from app.agent.evidence import Evidence
from app.agent.plan import PlanResult
from app.agent.report import Draft, Report
from app.agent.tools import ResearchLog
from app.agent.worker import RETRY_DELAY
from app.core.config import DEPTH_LIMITS, MAX_PARALLEL_WORKERS, Depth
from app.events import EventLog
from app.llm.fallback import Breakers
from app.llm.usage import ModelEvents, model_name
from app.tools.reader import PageReader
from app.tools.search import SearchProvider
from app.tools.urlguard import UrlGuard


@dataclass
class RunStore:
    """In memory for Phase 1; Postgres tables in Phase 3, behind the same methods."""
    evidence: dict[str, Evidence] = field(default_factory=dict)
    plan: PlanResult | None = None
    draft: Draft | None = None
    report: Report | None = None

    def add_evidence(self, items: list[Evidence]) -> list[str]:
        for item in items:
            self.evidence[item.id] = item
        return [item.id for item in items]


@dataclass
class ResearchContext:
    search: SearchProvider
    reader: PageReader
    worker: BaseChatModel
    planner: BaseChatModel | None = None          # not needed when the run starts from an approved plan
    assessor: BaseChatModel | None = None         # without one, the run does a single research round
    writer: BaseChatModel | None = None           # without one, the run ends after research (no report)
    fallbacks: dict[str, BaseChatModel] = field(default_factory=dict)   # by role (TECH_SPEC §5.2)
    events: EventLog = field(default_factory=EventLog)
    breakers: Breakers = field(default_factory=Breakers)  # remembers an outage for the rest of the run
    guard: UrlGuard = field(default_factory=UrlGuard)
    log: ResearchLog = field(default_factory=ResearchLog)
    store: RunStore = field(default_factory=RunStore)
    trace: dict[str, Any] = field(default_factory=dict)   # tracing callbacks and metadata, no secrets
    parallel: int = MAX_PARALLEL_WORKERS
    retry_delay: float = RETRY_DELAY                      # tests set 0
    budget: RunBudget | None = None
    persist: Any = None                                   # a RunPersister (app/runner/persist.py) in the service
    closers: list[Any] = field(default_factory=list)      # async callables that close HTTP clients after the run
    rounds: dict[int, RoundBudget] = field(default_factory=dict)
    _slots: asyncio.Semaphore | None = None
    _model_events: ModelEvents | None = None

    def config(self) -> dict[str, Any]:
        """The config every model call gets: tracing (if on) plus the callback that emits model_call events."""
        if self._model_events is None:
            names = {model_name(model) for model in self.fallbacks.values()} - {None}
            self._model_events = ModelEvents(self.events, names)
        return {**self.trace, "callbacks": [*self.trace.get("callbacks", []), self._model_events]}

    def run_budget(self, depth: Depth) -> RunBudget:
        if self.budget is None:
            self.budget = RunBudget(DEPTH_LIMITS[depth])
        return self.budget

    def round_budget(self, depth: Depth, round_: int, questions: int) -> RoundBudget:
        if round_ not in self.rounds:
            rounds_left = DEPTH_LIMITS[depth].extra_rounds - round_ + 1
            self.rounds[round_] = self.run_budget(depth).start_round(questions, first_round=round_ == 0,
                                                                     rounds_left=rounds_left)
        return self.rounds[round_]

    @property
    def slots(self) -> asyncio.Semaphore:
        if self._slots is None:
            self._slots = asyncio.Semaphore(self.parallel)
        return self._slots
