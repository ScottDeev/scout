"""Run events and the fallback models, with scripted models: no network, no quota."""
from app.events import EventLog
from app.graph.build import build_graph
from app.graph.run import run_research
from app.llm.fallback import Breakers, call_with_fallback
from tests.fakes import RoutedChatModel, ScriptedChatModel
from tests.test_graph import TWO, context, plan_reply, report_reply, scripts


class Failing(ScriptedChatModel):
    error: str = "503 UNAVAILABLE"

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.calls.append(list(messages))
        raise RuntimeError(self.error)


def test_events_are_numbered_in_order_and_seen_by_the_listener():
    seen = []
    log = EventLog(listener=seen.append)
    log.emit("plan_ready", questions=[])
    log.emit("error", where="x", message="y")
    assert [(e.seq, e.type) for e in log.events] == [(1, "plan_ready"), (2, "error")] and seen == log.events


async def test_a_whole_run_emits_events_from_plan_to_quality_with_small_payloads():
    ctx = context(RoutedChatModel(scripts=scripts()), planner=ScriptedChatModel(replies=[plan_reply()]))
    ctx.writer = ScriptedChatModel(replies=[report_reply("q1-e1", "q2-e1")])
    await run_research("Antibiotic sales in Ebomi", "quick", ctx, run_id="t")
    types = [e.type for e in ctx.events.events]
    assert types[0] == "run_status" and types[-1] == "run_status"
    assert ctx.events.events[-1].payload["status"] == "completed"
    for expected in ("plan_ready", "node_started", "tool_call_started", "tool_call_finished", "source_added",
                     "evidence_added", "model_call", "report_started", "report_delta", "report_ready", "quality"):
        assert expected in types, expected
    assert types.index("plan_ready") < types.index("evidence_added") < types.index("report_ready")
    research = [e.payload for e in ctx.events.of("node_started") if e.payload["node"] == "research"]
    assert sorted(p["question_id"] for p in research) == ["q1", "q2"]
    assert all(len(e.model_dump_json()) < 4000 for e in ctx.events.events)      # never page text
    calls = ctx.events.of("model_call")
    assert {c.payload["model"] for c in calls} == {"scripted", "routed"}
    assert not any(c.payload["fallback"] for c in calls)


async def test_a_question_agent_falls_back_after_its_retries_when_gemini_stays_overloaded():
    primary = RoutedChatModel(scripts={"q1": []}, fail={"q1": "503 UNAVAILABLE"})
    backup = RoutedChatModel(scripts={"q1": scripts()["q1"]}, model="backup-model")
    ctx = context(primary)
    ctx.fallbacks = {"worker": backup}
    state = await build_graph().ainvoke({"objective": "o", "depth": "quick", "questions": TWO[:1]}, context=ctx)
    assert state["questions"][0].status == "done" and state["errors"] == []
    assert primary.calls.count("q1") == 4             # first try and 3 retries, then the breaker skips it
    assert ctx.events.of("model_fallback") and ctx.events.of("model_fallback")[0].payload["model"] == "backup-model"
    assert sum(e.payload["fallback"] for e in ctx.events.of("model_call")) == 3


async def test_a_rate_limited_agent_switches_at_once_without_retrying():
    primary = RoutedChatModel(scripts={"q1": []}, fail={"q1": "429 RESOURCE_EXHAUSTED"})
    ctx = context(primary)
    ctx.fallbacks = {"worker": RoutedChatModel(scripts={"q1": scripts()["q1"]}, model="backup-model")}
    state = await build_graph().ainvoke({"objective": "o", "depth": "quick", "questions": TWO[:1]}, context=ctx)
    assert state["questions"][0].status == "done" and primary.calls.count("q1") == 1


async def test_the_planner_and_writer_fall_back_too():
    ctx = context(RoutedChatModel(scripts=scripts()), planner=Failing(replies=[], error="429 quota exceeded"))
    backup = ScriptedChatModel(replies=[plan_reply(), report_reply("q1-e1", "q2-e1")], model="gpt-oss")
    ctx.fallbacks = {"planner": backup, "writer": backup}
    ctx.writer = Failing(replies=[], error="429 quota exceeded")
    await run_research("Antibiotic sales in Ebomi", "quick", ctx, run_id="t")
    assert ctx.store.report is not None and "[1][2]" in ctx.store.report.markdown
    assert len(ctx.events.of("model_fallback")) == 2


async def test_without_a_fallback_the_error_is_raised_as_before():
    async def call(model):
        raise RuntimeError("429 quota exceeded")
    try:
        await call_with_fallback(call, object(), None, delay=0)
    except RuntimeError as error:
        assert "429" in str(error)
    else:
        raise AssertionError("expected the error")


async def test_a_non_provider_error_does_not_switch_models():
    used = []

    async def call(model):
        used.append(model)
        raise ValueError("a bug, not an outage")
    try:
        await call_with_fallback(call, "primary", "fallback", delay=0)
    except ValueError:
        pass
    assert used == ["primary"]



async def test_once_the_breaker_is_open_single_calls_skip_the_primary_until_the_cooldown_ends():
    now = [0.0]
    breakers = Breakers(cooldown=120, clock=lambda: now[0])
    used = []

    async def call(model):
        used.append(model)
        if model == "primary":
            raise RuntimeError("503 UNAVAILABLE")
        return model

    primary, backup = ScriptedChatModel(replies=[], model="primary"), ScriptedChatModel(replies=[], model="backup")

    async def named(model):
        return await call(model.model)
    assert await call_with_fallback(named, primary, backup, breakers=breakers, delay=0) == "backup"
    assert used == ["primary"] * 4 + ["backup"]
    used.clear()
    await call_with_fallback(named, primary, backup, breakers=breakers, delay=0)
    assert used == ["backup"]                                    # the breaker is open: no waiting
    now[0] = 121
    used.clear()
    await call_with_fallback(named, primary, backup, breakers=breakers, delay=0)
    assert used[0] == "primary"                                  # after the cooldown, the primary is tried again


async def test_a_breaker_for_one_model_does_not_affect_another():
    breakers = Breakers()
    flash, lite = ScriptedChatModel(replies=[], model="flash"), ScriptedChatModel(replies=[], model="flash-lite")
    breakers.trip(flash)
    assert breakers.is_open(flash) and not breakers.is_open(lite)
