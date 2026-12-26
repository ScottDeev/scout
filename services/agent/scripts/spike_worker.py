"""Phase 1 spike: can Gemini Flash-Lite call tools AND return structured output in one agent?

    uv run -m scripts.spike_worker            # at most 12 Flash-Lite calls (6 per strategy), 0 Tavily credits

Runs one question worker twice on a recorded topic, once per structured-output strategy:
- provider: Gemini's own JSON mode (ProviderStrategy)
- tool:     the answer comes back as a final "tool call" (ToolStrategy)
For each it reports whether a valid answer came back, which tools were called, and whether every
quote is really in a page the agent read. Results: evaluation/results/spikes/<date>-worker-spike.json
"""
import asyncio
import json
import sys
import time
from datetime import UTC, datetime

from langchain_core.messages import AIMessage

from app.agent.tools import ResearchLog, research_tools
from app.agent.worker import QuestionFindings, build_question_agent
from app.core.config import EVALUATION_DIR
from app.llm.models import chat_model, model_id
from app.observability.tracing import flush, tracing_config
from app.tools.fixtures import FixtureReader, FixtureSearch, TopicCorpus
from app.tools.quotes import verify_quote
from app.tools.urlguard import UrlGuard
from app.tools.urls import canonicalize
from evaluation.topics import load_topics

TOPIC_ID = "ng-sickle-cell-poc-tests"
QUESTION = ("How accurate is the HemoTypeSC point-of-care test for sickle cell disease compared with "
            "laboratory methods, according to studies in Nigeria?")
STRATEGIES = ("provider", "tool")


async def run_strategy(strategy: str, corpus: TopicCorpus, must_find_urls: list[set[str]]) -> dict:
    guard, log = UrlGuard(), ResearchLog()
    tools = research_tools(FixtureSearch(corpus), FixtureReader(corpus, guard), guard, log)
    agent = build_question_agent(chat_model("worker"), tools, strategy=strategy)
    config = tracing_config(f"spike-worker-{strategy}", session_id="spike-worker", tags=["spike", strategy],
                            metadata={"topic_id": TOPIC_ID})
    started = time.monotonic()
    report: dict = {"strategy": strategy, "model": model_id("worker")}
    try:
        result = await agent.ainvoke({"messages": [("human", QUESTION)]}, config=config)
    except Exception as error:  # noqa: BLE001 - the spike records any failure as a finding
        report.update(status="error", error=f"{type(error).__name__}: {str(error)[:400]}")
        return report | {"seconds": round(time.monotonic() - started, 1)}

    replies = [m for m in result["messages"] if isinstance(m, AIMessage)]
    tool_calls = [{"name": c["name"], "args": c["args"]} for m in replies for c in m.tool_calls]
    findings: QuestionFindings | None = result.get("structured_response")
    checks = []
    for item in findings.findings if findings else []:
        page = log.page(item.source_url)
        match = verify_quote(item.quote, page.text) if page else None
        checks.append({"claim": item.claim, "source_url": item.source_url, "read_by_agent": page is not None,
                       "quote_verified": bool(match and match.verified), "match": match.method if match else None})
    verified_urls = {canonicalize(c["source_url"]) for c in checks if c["quote_verified"]}
    usage = [m.usage_metadata or {} for m in replies]
    report.update(
        status="ok" if findings else "no structured answer",
        seconds=round(time.monotonic() - started, 1),
        model_calls=len(replies),
        tool_calls=tool_calls,
        pages_read=len(log.pages),
        findings=len(checks),
        quotes_verified=sum(c["quote_verified"] for c in checks),
        must_find_hit=sum(bool(urls & verified_urls) for urls in must_find_urls),
        must_find_total=len(must_find_urls),
        input_tokens=sum(u.get("input_tokens", 0) for u in usage),
        output_tokens=sum(u.get("output_tokens", 0) for u in usage),
        gaps=findings.gaps if findings else [],
        checks=checks,
    )
    return report


def summary_line(r: dict) -> str:
    if r["status"] == "error":
        return f"{r['strategy']:>8}: ERROR {r['error']}"
    return (f"{r['strategy']:>8}: {r['status']} · {r['model_calls']} model calls · "
            f"{len(r['tool_calls'])} tool calls · {r['pages_read']} pages read · "
            f"{r['quotes_verified']}/{r['findings']} quotes verified · "
            f"must-find {r['must_find_hit']}/{r['must_find_total']} · {r['seconds']}s")


async def main() -> int:
    topic = next(t for t in load_topics() if t.id == TOPIC_ID)
    path = TopicCorpus.path_for(TOPIC_ID)
    if not path.exists():
        print(f"No recorded corpus for {TOPIC_ID} on this machine.")
        return 1
    corpus = TopicCorpus.load(path)
    must_find_urls = [{canonicalize(e.url) for e in item.evidence} for item in topic.must_find]
    print(f"Question: {QUESTION}\nModel: {model_id('worker')} · at most 6 calls per strategy\n")
    reports = []
    for strategy in STRATEGIES:
        report = await run_strategy(strategy, corpus, must_find_urls)
        print(summary_line(report))
        for call in report.get("tool_calls", []):
            print(f"          {call['name']}({json.dumps(call['args'])[:110]})")
        reports.append(report)
    flush()
    out = EVALUATION_DIR / "results" / "spikes" / f"{datetime.now(UTC):%Y-%m-%d}-worker-spike.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"question": QUESTION, "topic_id": TOPIC_ID, "runs": reports}, indent=2) + "\n")
    print(f"\nFull results: {out.relative_to(EVALUATION_DIR.parent)}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
