"""The run budget: follow-up reserve, fair shares per question, and enforcement in the tools."""
from app.agent.budget import RunBudget, first_round_searches, reserve
from app.agent.tools import PAGE_BUDGET_USED, SEARCH_BUDGET_USED, ResearchLog, research_tools
from app.core.config import DEPTH_LIMITS, Limits
from app.tools.fixtures import FixtureReader, FixtureSearch, TopicCorpus
from app.tools.urlguard import UrlGuard

TOPIC = "synthetic-conflict-antibiotic-sales-survey"
WATCH = "https://www.ebomi-health-watch.example/reports/antibiotics-without-prescription-2024"


def limits(searches=10, pages=15, extra_rounds=2) -> Limits:
    return Limits(questions=5, searches=searches, pages=pages, extra_rounds=extra_rounds,
                  worker_model_calls=6, time_limit_s=600)


def test_a_share_is_kept_back_for_follow_ups_only_when_there_are_follow_ups():
    assert reserve(10, extra_rounds=2) == 3 and reserve(10, extra_rounds=0) == 0
    assert first_round_searches(DEPTH_LIMITS["standard"]) == 7
    assert first_round_searches(DEPTH_LIMITS["quick"]) == 4


def test_each_question_gets_a_fair_share_and_the_round_cannot_overspend():
    run = RunBudget(limits(searches=10))
    round0 = run.start_round(questions=3, first_round=True)          # pool 7, share ceil(7/3) = 3
    assert (round0.searches, round0.search_share) == (7, 3)
    a, b, c = (round0.for_question() for _ in range(3))
    assert [a.take_search() for _ in range(4)] == [True, True, True, False]   # share used up
    assert [b.take_search() for _ in range(3)] == [True, True, True]
    assert [c.take_search() for _ in range(2)] == [True, False]               # the round pool is empty
    assert run.searches_used == 7 and a.refused == ["search"]


def test_the_reserve_is_spent_only_in_follow_up_rounds():
    run = RunBudget(limits(searches=10))
    first = run.start_round(questions=1, first_round=True).for_question()
    while first.take_search():
        pass
    assert run.searches_used == 7
    follow_up = run.start_round(questions=1, first_round=False)
    assert follow_up.searches == 3                                    # exactly the reserve is left


def tools(budget):
    corpus = TopicCorpus.load(TopicCorpus.path_for(TOPIC, "synthetic"))
    guard, log = UrlGuard(), ResearchLog()
    search, read = research_tools(FixtureSearch(corpus), FixtureReader(corpus, guard), guard, log, budget)
    return search, read


async def test_tools_refuse_once_the_share_is_used_and_say_so():
    budget = RunBudget(limits(searches=1, pages=1, extra_rounds=0)).start_round(1, True).for_question()
    search, read = tools(budget)
    assert "Ebomi" in await search.ainvoke({"query": "Ebomi antibiotics"})
    refused = await search.ainvoke({"query": "anything else"})
    assert refused.startswith(SEARCH_BUDGET_USED) and f"Unread results from your searches: {WATCH}" in refused
    assert "<page" in await read.ainvoke({"url": WATCH})
    assert "<page" in await read.ainvoke({"url": WATCH})              # re-reading is free
    other = "https://www.ebomi-state-laws.example/drug-sales-law-2019"
    assert await read.ainvoke({"url": other}) == PAGE_BUDGET_USED
    assert (budget.searches_used, budget.pages_used) == (1, 1)


async def test_a_blocked_url_costs_nothing():
    budget = RunBudget(limits(pages=1, extra_rounds=0)).start_round(1, True).for_question()
    _, read = tools(budget)
    assert "blocked" in await read.ainvoke({"url": WATCH})            # never returned by a search
    assert budget.pages_used == 0
