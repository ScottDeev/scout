"""One model call, traced to Langfuse when it's configured (Phase 0, step 0.5; Phase 1, step 1.5).

    uv run -m scripts.trace_smoke                    # the worker model (gemini-3.5-flash-lite, 500 free a day)
    uv run -m scripts.trace_smoke --role fallback    # mistral-small-2603: can the fallback really answer?
    uv run -m scripts.trace_smoke --role judge       # mistral-medium-2604, needed in Phase 2

Makes exactly 1 call. The trace appears in Langfuse as "smoke-test" with tags ["smoke"].
"""
import argparse
import asyncio
import sys

from app.llm.models import chat_model, model_id
from app.observability.tracing import flush, langfuse_client, tracing_config


async def main(role: str) -> int:
    if langfuse_client() is None:
        print("Langfuse keys missing from services/agent/.env: the call runs, but isn't traced")
    model = chat_model(role)
    config = tracing_config("smoke-test", session_id="smoke", tags=["smoke"], metadata={"model": model_id(role)})
    try:
        reply = await model.ainvoke([("human", "Reply with exactly: Scout tracing works.")], config=config)
    except Exception as error:  # noqa: BLE001 - the point is to show the provider's answer
        print(f"{model_id(role)} failed: {type(error).__name__}: {str(error)[:300]}")
        return 1
    finally:
        flush()
    usage = reply.usage_metadata or {}
    print(f"{model_id(role)} replied: {reply.text.strip()!r} · {usage.get('total_tokens', '?')} tokens")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--role", default="worker", choices=["worker", "planner", "assessor", "writer",
                                                             "fallback", "judge"])
    sys.exit(asyncio.run(main(parser.parse_args().role)))
