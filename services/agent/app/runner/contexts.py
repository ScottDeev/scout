"""Build the research context for a run on the live web: the free-tier models and fallbacks (TECH_SPEC §5),
Tavily search and Scout's SSRF-guarded readers (§6). Own keys replace the models in step 3.5."""
from app.core.config import get_settings
from app.db.models import Run
from app.graph.context import ResearchContext
from app.llm.models import chat_model, fallback_model
from app.observability.tracing import tracing_config
from app.tools.fallback import FallbackReader, TavilyExtractReader
from app.tools.literature import NcbiReader, RoutingReader
from app.tools.reader import HttpReader
from app.tools.search import TavilySearch

ROLES = ("planner", "worker", "assessor", "writer")


def live_context(run: Run) -> ResearchContext:
    settings = get_settings()
    if settings.tavily_api_key is None:
        raise RuntimeError("TAVILY_API_KEY is not set")
    key = settings.tavily_api_key.get_secret_value()
    models = {role: chat_model(role, settings) for role in ROLES}
    fallbacks = {role: m for role in ROLES if (m := fallback_model(role, settings)) is not None}
    trace = tracing_config("scout-run", session_id=str(run.id), tags=["service", run.depth])
    ctx = ResearchContext(search=TavilySearch(key), reader=None, worker=models["worker"], planner=models["planner"],
                          assessor=models["assessor"], writer=models["writer"], fallbacks=fallbacks, trace=trace)
    http, ncbi = HttpReader(ctx.guard, settings), NcbiReader(ctx.guard, settings)
    ctx.reader = RoutingReader(ncbi, FallbackReader(http, TavilyExtractReader(key, settings.page_max_chars)))
    ctx.closers = [http.aclose, ncbi.aclose]
    return ctx
