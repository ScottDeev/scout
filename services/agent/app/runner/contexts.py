"""Build the research context for a run on the live web: the free-tier models and fallbacks (TECH_SPEC §5),
Tavily search and Scout's SSRF-guarded readers (§6). With an own key (§11.3), the models are the user's,
built on their key, with no fallback: falling back would quietly spend Scout's free quota on their run."""
from app.core.config import get_settings
from app.db.models import Run
from app.graph.context import ResearchContext
from app.llm.models import chat_model, fallback_model, own_model
from app.llm.policy import ROLE_TIER
from app.observability.tracing import tracing_config
from app.runner.keys import OwnKey
from app.tools.fallback import FallbackReader, TavilyExtractReader
from app.tools.literature import NcbiReader, RoutingReader
from app.tools.reader import HttpReader
from app.tools.search import TavilySearch

ROLES = ("planner", "worker", "assessor", "writer")


def live_context(run: Run, own: OwnKey | None = None) -> ResearchContext:
    settings = get_settings()
    search_key = own.tavily if own and own.tavily else settings.tavily_api_key
    if search_key is None:
        raise RuntimeError("TAVILY_API_KEY is not set")
    key = search_key.get_secret_value()
    if own is None:
        models = {role: chat_model(role, settings) for role in ROLES}
        fallbacks = {role: m for role in ROLES if (m := fallback_model(role, settings)) is not None}
    else:
        models = {role: own_model(own.provider, own.strong if ROLE_TIER[role] == "strong" else own.cheap, own.key)
                  for role in ROLES}
        fallbacks = {}
    trace = tracing_config("scout-run", session_id=str(run.id), tags=["service", run.depth, run.mode])
    ctx = ResearchContext(search=TavilySearch(key), reader=None, worker=models["worker"], planner=models["planner"],
                          assessor=models["assessor"], writer=models["writer"], fallbacks=fallbacks, trace=trace)
    http, ncbi = HttpReader(ctx.guard, settings), NcbiReader(ctx.guard, settings)
    ctx.reader = RoutingReader(ncbi, FallbackReader(http, TavilyExtractReader(key, settings.page_max_chars)))
    ctx.closers = [http.aclose, ncbi.aclose]
    return ctx
