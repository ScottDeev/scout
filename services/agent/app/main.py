"""The Scout service: FastAPI routes and the runner, in one process (TECH_SPEC §1).

    uv run uvicorn app.main:app --reload      # local: http://localhost:8000/docs

Startup: check the auth setting, migrate the database (under an advisory lock), start the runner (its first
pass resumes runs a previous process left behind). Shutdown: stop the runner; running runs keep their
checkpoints and resume next time.
"""
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.ext.asyncio import AsyncEngine

from app.api import health, runs, usage
from app.core.auth import check_auth_config
from app.core.config import get_settings
from app.db.migrate import migrate
from app.db.session import make_engine, make_sessions
from app.runner.contexts import live_context
from app.runner.runner import ContextFactory, Runner


def create_app(*, engine_factory: Callable[[], AsyncEngine] = make_engine,
               make_context: ContextFactory = live_context, **runner_options) -> FastAPI:
    settings = get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        check_auth_config(settings)
        engine = engine_factory()
        if settings.migrate_on_start:
            await migrate(engine)
        app.state.settings = settings
        app.state.sessions = make_sessions(engine)
        app.state.runner = Runner(app.state.sessions, engine.url.render_as_string(hide_password=False),
                                  make_context, **runner_options)
        app.state.runner.start()
        try:
            yield
        finally:
            await app.state.runner.stop()
            await engine.dispose()

    app = FastAPI(title="Scout", version="0.1.0", lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["GET", "POST"],
                       allow_headers=["Authorization", "Content-Type", "Last-Event-ID"], allow_credentials=False)
    app.include_router(health.router)
    app.include_router(runs.router)
    app.include_router(usage.router)
    return app


app = create_app()
