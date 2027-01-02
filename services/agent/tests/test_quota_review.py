"""Quotas (TECH_SPEC §11.2) and plan review (PRD §4.2) through the HTTP API, with scripted models.

Needs TEST_DATABASE_URL, like tests/test_db.py.
"""
import asyncio

import pytest
from sqlalchemy import func, select

from app.db.models import Question, Run, UsageDaily
from app.db.session import make_sessions
from app.repositories import usage
from tests.fakes import ScriptedChatModel
from tests.test_api import ME, OBJECTIVE, SOMEONE_ELSE, api, wait_status
from tests.test_db import engine, needs_db  # noqa: F401  (engine is a fixture)
from tests.test_graph import report_reply
from tests.test_persist import full_context
from tests.test_runner import hanging_context

pytestmark = needs_db


def with_settings(client, **changes):
    client.app.state.settings = client.app.state.settings.model_copy(update=changes)


async def create(client, headers=ME, **body):
    return await client.post("/api/runs", json={"objective": OBJECTIVE, **body}, headers=headers)


# ── Quotas ───────────────────────────────────────────────────────────────────────────────────────────────────
async def test_the_third_free_run_of_the_day_is_refused(engine):  # noqa: F811
    async with api(make_context=lambda run: hanging_context()) as client:
        assert (await create(client)).status_code == 202
        assert (await create(client)).status_code == 202
        refused = await create(client)
        assert refused.status_code == 429 and refused.json()["detail"]["reason"] == "user_daily"
        mine = (await client.get("/api/me/usage", headers=ME)).json()
        assert (mine["runs_today"], mine["remaining"]) == (2, 0)
        assert (await create(client, headers=SOMEONE_ELSE)).status_code == 202   # a per-user limit
        assert (await client.get("/api/runs", headers=ME)).json()["runs"].__len__() == 2  # refused: no run row


async def test_the_daily_cap_across_all_users(engine):  # noqa: F811
    async with api(make_context=lambda run: hanging_context()) as client:
        with_settings(client, free_runs_global_per_day=1)
        assert (await create(client)).status_code == 202
        refused = await create(client, headers=SOMEONE_ELSE)
        assert refused.status_code == 429 and refused.json()["detail"]["reason"] == "global_daily"
        assert (await client.get("/api/capacity")).json()["free_runs_left_today"] == 0   # public: no sign-in


async def test_simultaneous_requests_cannot_overshoot_the_quota(engine):  # noqa: F811
    async with api(make_context=lambda run: hanging_context()) as client:
        results = await asyncio.gather(*(create(client) for _ in range(6)))
        assert sorted(r.status_code for r in results) == [202, 202, 429, 429, 429, 429]
        async with client.app.state.sessions() as s:
            assert await s.scalar(select(func.count()).select_from(Run)) == 2
            row = await s.scalar(select(UsageDaily).where(UsageDaily.user_id == "user_1"))
            assert row.runs == 2                                                  # refused requests didn't count


async def test_no_run_starts_when_the_months_searches_are_used_up(engine):  # noqa: F811
    async with api(make_context=lambda run: hanging_context()) as client:
        with_settings(client, search_credits_per_month=7)          # a quick run may need 5
        async with client.app.state.sessions() as s, s.begin():
            await usage.add_search_credits(s, 3)
        refused = await create(client)
        assert refused.status_code == 429 and refused.json()["detail"]["reason"] == "search_credits"
        assert (await client.get("/api/capacity")).json()["search_credits_left"] == 4


async def test_searches_a_run_makes_are_counted_against_the_month(engine):  # noqa: F811
    async with api() as client:
        run_id = (await create(client)).json()["run_id"]
        await wait_status(client, run_id, {"completed"})
        before = client.app.state.settings.search_credits_per_month
        left = (await client.get("/api/capacity")).json()["search_credits_left"]
        assert 0 < before - left <= 5                               # what the scripted run actually searched


# ── Plan review ──────────────────────────────────────────────────────────────────────────────────────────────
async def test_approving_the_plan_runs_it_unchanged(engine):  # noqa: F811
    async with api() as client:
        run_id = (await create(client, review_plan=True)).json()["run_id"]
        paused = await wait_status(client, run_id, {"awaiting_review", "completed", "failed"})
        assert paused["status"] == "awaiting_review" and len(paused["questions"]) == 2
        events = (await client.get(f"/api/runs/{run_id}/events", headers=ME)).text
        assert "plan_review_requested" in events
        assert (await client.post(f"/api/runs/{run_id}/plan", json={"approve": True}, headers=ME)).status_code == 202
        done = await wait_status(client, run_id, {"completed", "failed"})
        assert done["status"] == "completed" and [q["status"] for q in done["questions"]] == ["done", "done"]


def edited_context():
    ctx = full_context()
    ctx.writer = ScriptedChatModel(replies=[report_reply("q1-e1")])   # only one question is left to cite
    return ctx


async def test_an_edited_plan_replaces_the_models_plan(engine):  # noqa: F811
    async with api(make_context=lambda run: edited_context()) as client:
        run_id = (await create(client, review_plan=True)).json()["run_id"]
        paused = await wait_status(client, run_id, {"awaiting_review"})
        keep = paused["questions"][0]
        edit = {"questions": [{"question": keep["text"], "why": "the user only cares about this",
                               "queries": ["Ebomi antibiotics without prescription"], "expected_evidence": "survey"}]}
        assert (await client.post(f"/api/runs/{run_id}/plan", json=edit, headers=ME)).status_code == 202
        done = await wait_status(client, run_id, {"completed", "failed"})
        assert done["status"] == "completed"
        assert [(q["id"], q["status"]) for q in done["questions"]] == [("q1", "done")]  # q2 was never researched
        async with make_sessions(engine)() as s:
            run = await s.get(Run, run_id)
            assert run.review_decision["questions"][0]["why"] == "the user only cares about this"
            assert await s.scalar(select(func.count()).select_from(Question).where(Question.run_id == run.id)) == 1


@pytest.mark.parametrize("body, code", [({"approve": False}, 422), ({}, 422)])
async def test_a_decision_must_approve_or_edit(engine, body, code):  # noqa: F811
    async with api() as client:
        run_id = (await create(client, review_plan=True)).json()["run_id"]
        await wait_status(client, run_id, {"awaiting_review"})
        assert (await client.post(f"/api/runs/{run_id}/plan", json=body, headers=ME)).status_code == code


async def test_an_edit_cannot_exceed_the_depths_question_limit(engine):  # noqa: F811
    async with api() as client:
        run_id = (await create(client, review_plan=True)).json()["run_id"]
        await wait_status(client, run_id, {"awaiting_review"})
        q = {"question": "What does the law say about it in Ebomi?", "why": "w", "queries": ["Ebomi law"],
             "expected_evidence": "law"}
        response = await client.post(f"/api/runs/{run_id}/plan", json={"questions": [q] * 4}, headers=ME)
        assert response.status_code == 422                                  # quick allows 3


async def test_only_a_paused_run_takes_a_decision(engine):  # noqa: F811
    async with api() as client:
        run_id = (await create(client)).json()["run_id"]
        await wait_status(client, run_id, {"completed"})
        response = await client.post(f"/api/runs/{run_id}/plan", json={"approve": True}, headers=ME)
        assert response.status_code == 409
        other = await client.post(f"/api/runs/{run_id}/plan", json={"approve": True}, headers=SOMEONE_ELSE)
        assert other.status_code == 404
