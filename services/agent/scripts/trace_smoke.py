"""One model call, traced to Langfuse when it's configured (Phase 0, step 0.5; Phase 1, step 1.5).

    uv run -m scripts.trace_smoke                              # the worker model (gemini-3.5-flash-lite)
    uv run -m scripts.trace_smoke --role writer --fallback     # the writer's fallback (Groq gpt-oss-120b)
    uv run -m scripts.trace_smoke --role worker --fallback     # the agents' fallback (gemini-3.1-flash-lite)
    uv run -m scripts.trace_smoke --role judge                 # the Phase 2 judge (Groq gpt-oss-120b)

A key check that only lists models can pass while generating fails (Mistral, 2026-12-28): this generates.

Makes exactly 1 call. The trace appears in Langfuse as "smoke-test" with tags ["smoke"].
"""
import argparse
import asyncio
import sys

from app.llm.models import chat_model, model_id
from app.llm.policy import FALLBACK_MODELS
from app.observability.tracing import flush, langfuse_client, tracing_config


async def main(role: str, fallback: bool) -> int:
    if langfuse_client() is None:
        print("Langfuse keys missing from services/agent/.env: the call runs, but isn't traced")
    name = FALLBACK_MODELS[role] if fallback else model_id(role)
    model = chat_model(role, model=name)
    config = tracing_config("smoke-test", session_id="smoke", tags=["smoke"], metadata={"model": name})
    try:
        reply = await model.ainvoke([("human", "Reply with exactly: Scout tracing works.")], config=config)
    except Exception as error:  # noqa: BLE001 - the point is to show the provider's answer
        print(f"{name} failed: {type(error).__name__}: {str(error)[:300]}")
        return 1
    finally:
        flush()
    usage = reply.usage_metadata or {}
    print(f"{name} replied: {reply.text.strip()!r} · {usage.get('total_tokens', '?')} tokens")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--role", default="worker", choices=["worker", "planner", "assessor", "writer", "judge"])
    parser.add_argument("--fallback", action="store_true", help="call the role's fallback model instead")
    args = parser.parse_args()
    if args.fallback and args.role not in FALLBACK_MODELS:
        parser.error(f"{args.role} has no fallback")
    sys.exit(asyncio.run(main(args.role, args.fallback)))
