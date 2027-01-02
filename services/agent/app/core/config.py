"""Settings, read from the environment and services/agent/.env."""
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

SERVICE_DIR = Path(__file__).resolve().parents[2]          # services/agent/
EVALUATION_DIR = SERVICE_DIR / "evaluation"
FIXTURES_DIR = EVALUATION_DIR / "fixtures"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=SERVICE_DIR / ".env", env_file_encoding="utf-8", extra="ignore")

    environment: str = "development"

    # Provider keys. SecretStr keeps them out of reprs and logs.
    gemini_api_key: SecretStr | None = None
    mistral_api_key: SecretStr | None = None      # no longer used: Mistral's free API is gone
    groq_api_key: SecretStr | None = None
    tavily_api_key: SecretStr | None = None
    langfuse_public_key: str | None = None
    langfuse_secret_key: SecretStr | None = None
    langfuse_host: str = "https://cloud.langfuse.com"

    # Postgres (TECH_SPEC §7). Local: docker compose (see .env.example). Production: Neon's pooled URL.
    database_url: SecretStr | None = None
    test_database_url: SecretStr | None = None    # wiped by tests/test_db.py: never real data

    # API (TECH_SPEC §10-11). AUTH_MODE=dev accepts "dev:<user>" tokens, for local work and tests only.
    auth_mode: Literal["dev", "clerk"] = "dev"
    clerk_issuer: str | None = None                   # e.g. https://your-app.clerk.accounts.dev (Frontend API URL)
    clerk_authorized_parties: list[str] = ["http://localhost:3000"]   # the frontend origins allowed to use tokens
    cors_origins: list[str] = ["http://localhost:3000"]
    migrate_on_start: bool = True
    sse_keepalive_seconds: float = 15.0

    # Quotas (TECH_SPEC §11.2), counted per UTC day. Own-key runs don't count.
    free_runs_per_user_per_day: int = 2
    free_runs_global_per_day: int = 8
    search_credits_per_month: int = 1000               # Tavily's free plan

    # Runner (TECH_SPEC §8)
    max_concurrent_runs: int = 1          # 512 MB of memory and free-tier rate limits
    lease_seconds: float = 120.0          # a claimed run is ours until then; renewed by the heartbeat
    heartbeat_seconds: float = 30.0
    max_attempts: int = 3                 # a run that keeps killing the process is failed, not retried forever

    # Page reading limits (TECH_SPEC §6.2)
    page_timeout_seconds: float = 10.0
    page_max_bytes: int = 2_000_000
    page_max_chars: int = 12_000
    page_max_redirects: int = 3
    pdf_max_bytes: int = 15_000_000
    pdf_max_pages: int = 30
    user_agent: str = "ScoutResearchBot/0.1 (research agent; portfolio project)"


@lru_cache
def get_settings() -> Settings:
    return Settings()


# Research limits by depth (PRD §6). Enforced in code: prompts only describe them.
Depth = Literal["quick", "standard", "deep"]


class Limits(BaseModel):
    model_config = ConfigDict(frozen=True)

    questions: int            # research questions in the plan
    searches: int             # web searches, whole run
    pages: int                # pages read, whole run
    extra_rounds: int         # follow-up rounds after the coverage check
    worker_model_calls: int   # per question agent
    time_limit_s: int         # whole run


DEPTH_LIMITS: dict[Depth, Limits] = {
    "quick": Limits(questions=3, searches=5, pages=8, extra_rounds=1, worker_model_calls=4, time_limit_s=300),
    "standard": Limits(questions=5, searches=10, pages=15, extra_rounds=2, worker_model_calls=6, time_limit_s=600),
    "deep": Limits(questions=8, searches=16, pages=24, extra_rounds=2, worker_model_calls=8, time_limit_s=1200),
}
# Pages were 5/10/16 in PRD v2.0. Reading uses our own fetcher (free); only searches spend Tavily
# credits, so pages were raised (PRD §6, 🔄 2026-12-26) and searches kept.
QUERIES_PER_QUESTION = 2      # starting queries the planner may suggest per question
FOLLOWUP_SHARE = 0.3          # share of searches and pages kept back for coverage follow-up rounds
MAX_PARALLEL_WORKERS = 3      # question agents running at once (Flash-Lite allows 15 requests a minute)
