"""One traced model call, to confirm Langfuse receives traces (Phase 0, step 0.5).

    uv run -m scripts.trace_smoke

Makes 1 call to the worker model (gemini-3.5-flash-lite, 500 free calls a day), then flushes.
The trace appears in Langfuse as "smoke-test" with tags ["smoke"].
"""
import asyncio
import sys

from app.llm.models import chat_model, model_id
from app.observability.tracing import flush, langfuse_client, tracing_config


async def main() -> int:
    if langfuse_client() is None:
        print("Langfuse keys missing from services/agent/.env: tracing is off")
        return 1
    model = chat_model("worker")
    config = tracing_config("smoke-test", session_id="smoke", tags=["smoke"], metadata={"model": model_id("worker")})
    reply = await model.ainvoke([("human", "Reply with exactly: Scout tracing works.")], config=config)
    flush()
    usage = reply.usage_metadata or {}
    print(f"{model_id('worker')} replied: {reply.text.strip()!r} · {usage.get('total_tokens', '?')} tokens")
    print("Open Langfuse → Tracing: a 'smoke-test' trace should be at the top.")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
