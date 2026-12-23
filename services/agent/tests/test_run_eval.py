import pytest

from app.tools.fixtures import TopicCorpus
from evaluation import run_eval
from evaluation.reports import CitedReport
from evaluation.topics import load_topics
from tests.test_baselines import FakeWriter

EMPTY = CitedReport(summary="s", findings=[], conflicts=[], limitations=[])


def synthetic_pairs():
    return [(t, TopicCorpus.load(TopicCorpus.path_for(t.id, "synthetic"))) for t in load_topics() if t.kind != "real"]


async def test_a_run_resumes_and_skips_scored_topics(tmp_path):
    path, pairs = tmp_path / "x-b0.jsonl", synthetic_pairs()
    assert await run_eval.run(pairs, FakeWriter(EMPTY), path, min_interval=0, limit=2) == 2
    assert await run_eval.run(pairs, FakeWriter(EMPTY), path, min_interval=0, limit=None) == len(pairs) - 2
    assert await run_eval.run(pairs, FakeWriter(EMPTY), path, min_interval=0, limit=None) == 0
    assert len(run_eval.latest_ok(run_eval.load_records(path))) == len(pairs)


class RateLimitedWriter:
    async def ainvoke(self, messages, config=None):
        raise RuntimeError("429 RESOURCE_EXHAUSTED: quota exceeded")


async def test_a_rate_limit_stops_the_run_without_writing_a_result(tmp_path):
    path = tmp_path / "x-b0.jsonl"
    with pytest.raises(run_eval.RateLimited):
        await run_eval.run(synthetic_pairs(), RateLimitedWriter(), path, min_interval=0, limit=None)
    assert not path.exists() or path.read_text() == ""


class FlakyWriter:
    """Overloaded for the first `failures` calls, then fine."""
    def __init__(self, failures: int):
        self.failures, self.calls = failures, 0

    async def ainvoke(self, messages, config=None):
        self.calls += 1
        if self.calls <= self.failures:
            raise RuntimeError("503 UNAVAILABLE: This model is currently experiencing high demand.")
        return await FakeWriter(EMPTY).ainvoke(messages)


async def test_an_overloaded_provider_is_retried_then_succeeds(tmp_path):
    path, pairs = tmp_path / "x-b0.jsonl", synthetic_pairs()[:1]
    writer = FlakyWriter(failures=2)
    await run_eval.run(pairs, writer, path, min_interval=0, limit=None, waits=(0, 0, 0))
    [record] = run_eval.load_records(path)
    assert record.status == "ok" and writer.calls == 3


async def test_a_provider_that_stays_overloaded_stops_the_run_and_records_nothing(tmp_path):
    path = tmp_path / "x-b0.jsonl"
    with pytest.raises(run_eval.ProviderUnavailable):
        await run_eval.run(synthetic_pairs(), FlakyWriter(failures=99), path, min_interval=0, limit=None,
                           waits=(0, 0))
    assert not path.exists() or path.read_text() == ""


class BrokenWriter:
    async def ainvoke(self, messages, config=None):
        raise ValueError("bad response")


async def test_other_errors_are_recorded_and_retried_on_the_next_run(tmp_path):
    path, pairs = tmp_path / "x-b0.jsonl", synthetic_pairs()[:1]
    await run_eval.run(pairs, BrokenWriter(), path, min_interval=0, limit=None)
    [record] = run_eval.load_records(path)
    assert record.status == "error" and "bad response" in record.error
    assert await run_eval.run(pairs, FakeWriter(EMPTY), path, min_interval=0, limit=None) == 1


def test_summary_file_is_written_next_to_the_results(tmp_path):
    path = tmp_path / "x-b0.jsonl"
    path.write_text("")
    summary = run_eval.write_summary(path)
    assert summary["topics"] == 0 and (tmp_path / "x-b0.summary.json").exists()


def test_each_model_gets_its_own_results_file():
    flash = run_eval.results_path("google_genai:gemini-3.8-flash", new=True)
    other = run_eval.results_path("google_genai:gemini-3.5-flash", new=True)
    assert flash.name.endswith("-b0-gemini-3.8-flash.jsonl") and flash != other


@pytest.mark.parametrize("error", [
    RuntimeError("503 UNAVAILABLE"), TimeoutError(), type("ReadTimeout", (Exception,), {})(),
])
def test_overloads_and_timeouts_are_retried(error):
    assert run_eval.is_overload(error) and not run_eval.is_rate_limit(error)


def test_pace_comes_from_the_model_limits_and_warns_past_the_daily_cap():
    assert run_eval.pace("google_genai:gemini-3.6-flash") == 15.0
    assert run_eval.pace("unknown:model") == run_eval.FALLBACK_INTERVAL
    assert "20 a day" in run_eval.daily_warning("google_genai:gemini-3.6-flash", 30)
    assert run_eval.daily_warning("google_genai:gemini-3.6-flash", 15) is None
