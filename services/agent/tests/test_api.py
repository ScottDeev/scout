"""The HTTP API and the live event stream (TECH_SPEC §9-10), with the real runner and scripted models.

Needs TEST_DATABASE_URL, like tests/test_db.py (except the checks that don't touch the database).
"""
import asyncio
import json
from contextlib import asynccontextmanager

import httpx
import pytest

from app.api.stream import run_events
from app.core.auth import check_auth_config
from app.core.config import Settings
from app.db.session import make_engine, transaction
from app.main import create_app
from app.repositories.runs import create_run
from tests.test_db import URL, engine, needs_db  # noqa: F401  (engine is a fixture)
from tests.test_persist import full_context
from tests.test_runner import hanging_context

ME = {"Authorization": "Bearer dev:user_1"}
SOMEONE_ELSE = {"Authorization": "Bearer dev:user_2"}
OBJECTIVE = "Antibiotic sales without prescription in Ebomi State"


@asynccontextmanager
async def api(make_context=lambda run, own=None: full_context(), **options):
    app = create_app(engine_factory=lambda: make_engine(URL), make_context=make_context, **options)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://scout") as client:
            client.app = app
            yield client


async def wait_status(client, run_id, wanted, timeout=10.0):
    async with asyncio.timeout(timeout):
        while True:
            body = (await client.get(f"/api/runs/{run_id}", headers=ME)).json()
            if body["status"] in wanted:
                return body
            await asyncio.sleep(0.02)


def parse_sse(text: str) -> list[dict]:
    events = []
    for block in text.strip().split("\n\n"):
        data = [line.removeprefix("data: ") for line in block.splitlines() if line.startswith("data: ")]
        if data:
            events.append(json.loads(data[0]))
    return events


# ── No database needed ───────────────────────────────────────────────────────────────────────────────────────
def test_dev_auth_is_refused_in_production():
    with pytest.raises(RuntimeError, match="not allowed in production"):
        check_auth_config(Settings(environment="production", auth_mode="dev"))
    check_auth_config(Settings(environment="development", auth_mode="dev"))


# ── With the database ────────────────────────────────────────────────────────────────────────────────────────
@needs_db
async def test_health_needs_no_sign_in(engine):  # noqa: F811
    async with api() as client:
        response = await client.get("/api/health")
    assert response.status_code == 200 and response.json()["status"] == "ok"


@needs_db
@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer nonsense"}, {"Authorization": "dev:user_1"}])
async def test_runs_need_a_valid_token(engine, headers):  # noqa: F811
    async with api() as client:
        assert (await client.get("/api/runs", headers=headers)).status_code == 401


@needs_db
@pytest.mark.parametrize("body", [{"objective": "too short"}, {"objective": OBJECTIVE, "depth": "huge"},
                                  {"objective": "x" * 501}])
async def test_invalid_requests_are_rejected(engine, body):  # noqa: F811
    async with api() as client:
        assert (await client.post("/api/runs", json=body, headers=ME)).status_code == 422


@needs_db
async def test_a_run_from_request_to_report(engine):  # noqa: F811
    async with api() as client:
        created = await client.post("/api/runs", json={"objective": f"  {OBJECTIVE}  "}, headers=ME)
        assert created.status_code == 202 and created.json()["status"] == "queued"
        run_id = created.json()["run_id"]
        detail = await wait_status(client, run_id, {"completed", "failed"})
        assert detail["status"] == "completed" and detail["objective"] == OBJECTIVE   # stripped
        assert [q["status"] for q in detail["questions"]] == ["done", "done"]
        assert detail["counts"] == {"sources": 2, "sources_ok": 2, "evidence": 2, "verified": 2, "conflicts": 0}
        assert detail["has_report"] is True
        report = (await client.get(f"/api/runs/{run_id}/report", headers=ME)).json()
        assert "Answer [1][2]." in report["markdown"] and len(report["citations"]) == 2
        sources = (await client.get(f"/api/runs/{run_id}/sources", headers=ME)).json()
        assert len(sources) == 2 and "text" not in sources[0]                  # page text stays server-side
        evidence = (await client.get(f"/api/runs/{run_id}/evidence", headers=ME)).json()
        assert {e["verdict"] for e in evidence["evidence"]} == {"verified"}


@needs_db
async def test_the_event_stream_replays_a_finished_run_and_resumes_from_last_event_id(engine):  # noqa: F811
    async with api() as client:
        run_id = (await client.post("/api/runs", json={"objective": OBJECTIVE}, headers=ME)).json()["run_id"]
        await wait_status(client, run_id, {"completed"})
        response = await client.get(f"/api/runs/{run_id}/events", headers=ME)
        assert response.headers["content-type"].startswith("text/event-stream")
        events = parse_sse(response.text)
        assert [e["seq"] for e in events] == list(range(1, len(events) + 1))
        assert events[-1]["type"] == "run_status" and events[-1]["payload"]["status"] == "completed"
        tail = parse_sse((await client.get(f"/api/runs/{run_id}/events",
                                           headers={**ME, "Last-Event-ID": "5"})).text)
        assert [e["seq"] for e in tail] == list(range(6, len(events) + 1))   # only what was missed


@needs_db
async def test_a_browser_joining_mid_step_gets_everything_then_live_events(engine):  # noqa: F811
    async with api(make_context=hanging_context) as client:
        run_id = (await client.post("/api/runs", json={"objective": OBJECTIVE}, headers=ME)).json()["run_id"]
        await wait_status(client, run_id, {"researching"})
        state = client.app.state
        stream = run_events(__import__("uuid").UUID(run_id), 0, state.sessions, state.runner.bus, keepalive=0.05)
        received: list[dict] = []

        async def read():
            async for chunk in stream:
                if chunk.startswith("id:"):
                    received.append(json.loads(chunk.split("data: ", 1)[1]))

        reader = asyncio.create_task(read())
        await asyncio.sleep(0.2)
        # The research step is still running, so its events aren't saved yet: they came from the bus.
        assert any(e["type"] == "tool_call_started" for e in received)
        cancel = await client.post(f"/api/runs/{run_id}/cancel", headers=ME)
        assert cancel.status_code == 202 and cancel.json()["status"] == "cancelling"
        await asyncio.wait_for(reader, 5)
    assert [e["seq"] for e in received] == list(range(1, len(received) + 1))   # no gap, no repeat
    assert received[-1]["type"] == "run_status" and received[-1]["payload"]["status"] == "cancelled"


@needs_db
async def test_cancelling_twice_is_a_conflict(engine):  # noqa: F811
    async with api(make_context=hanging_context) as client:
        run_id = (await client.post("/api/runs", json={"objective": OBJECTIVE}, headers=ME)).json()["run_id"]
        await wait_status(client, run_id, {"researching"})
        assert (await client.post(f"/api/runs/{run_id}/cancel", headers=ME)).status_code == 202
        await wait_status(client, run_id, {"cancelled"})
        assert (await client.post(f"/api/runs/{run_id}/cancel", headers=ME)).status_code == 409


@needs_db
async def test_nobody_else_can_see_or_touch_my_runs(engine):  # noqa: F811
    async with api() as client:
        run_id = (await client.post("/api/runs", json={"objective": OBJECTIVE}, headers=ME)).json()["run_id"]
        await wait_status(client, run_id, {"completed"})
        for path in ("", "/report", "/sources", "/evidence", "/events"):
            assert (await client.get(f"/api/runs/{run_id}{path}", headers=SOMEONE_ELSE)).status_code == 404, path
        assert (await client.post(f"/api/runs/{run_id}/cancel", headers=SOMEONE_ELSE)).status_code == 404
        assert (await client.get("/api/runs", headers=SOMEONE_ELSE)).json()["runs"] == []
        unknown = "00000000-0000-0000-0000-000000000000"
        assert (await client.get(f"/api/runs/{unknown}", headers=ME)).status_code == 404   # same answer


@needs_db
async def test_my_runs_are_listed_newest_first_in_pages(engine):  # noqa: F811
    async with api() as client:
        sessions = client.app.state.sessions
        for i in range(3):                                     # straight into the table: the runner stays asleep
            async with transaction(sessions) as s:
                await create_run(s, "user_1", f"{OBJECTIVE} {i}", "quick")
        first = (await client.get("/api/runs?limit=2", headers=ME)).json()
        assert [r["objective"][-1] for r in first["runs"]] == ["2", "1"] and first["next_before"]
        second = (await client.get("/api/runs", params={"limit": 2, "before": first["next_before"]},
                                   headers=ME)).json()
        assert [r["objective"][-1] for r in second["runs"]] == ["0"] and second["next_before"] is None
