"""The spike's reporting, run with a scripted model so the real run can't fail on a bug of ours."""
from app.tools.fixtures import TopicCorpus
from app.tools.urls import canonicalize
from scripts import spike_worker
from tests.fakes import ScriptedChatModel
from tests.test_worker import TOPIC, WATCH, answer, call


async def test_spike_reports_calls_reads_and_verified_quotes(monkeypatch):
    corpus = TopicCorpus.load(TopicCorpus.path_for(TOPIC, "synthetic"))
    model = ScriptedChatModel(replies=[call("web_search", {"query": "Ebomi antibiotics"}, "1"),
                                       call("read_page", {"url": WATCH}, "2"), answer()])
    monkeypatch.setattr(spike_worker, "chat_model", lambda role: model)
    report = await spike_worker.run_strategy("tool", corpus, [{canonicalize(WATCH)}, {"https://other.example"}])
    assert report["status"] == "ok" and report["model_calls"] == 3 and report["pages_read"] == 1
    assert report["quotes_verified"] == 1 and report["must_find_hit"] == 1 and report["must_find_total"] == 2
    assert report["checks"][0]["quote_verified"]


async def test_spike_records_a_provider_error_instead_of_crashing(monkeypatch):
    corpus = TopicCorpus.load(TopicCorpus.path_for(TOPIC, "synthetic"))

    class Broken(ScriptedChatModel):
        def _generate(self, *args, **kwargs):
            raise RuntimeError("400 INVALID_ARGUMENT: tools and response schema together")

    monkeypatch.setattr(spike_worker, "chat_model", lambda role: Broken(replies=[]))
    report = await spike_worker.run_strategy("provider", corpus, [])
    assert report["status"] == "error" and "INVALID_ARGUMENT" in report["error"]
