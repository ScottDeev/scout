"""Settings, read from the environment and services/agent/.env."""
from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

SERVICE_DIR = Path(__file__).resolve().parents[2]          # services/agent/
EVALUATION_DIR = SERVICE_DIR / "evaluation"
FIXTURES_DIR = EVALUATION_DIR / "fixtures"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=SERVICE_DIR / ".env", env_file_encoding="utf-8", extra="ignore")

    environment: str = "development"

    # Provider keys. SecretStr keeps them out of reprs and logs.
    gemini_api_key: SecretStr | None = None
    mistral_api_key: SecretStr | None = None
    tavily_api_key: SecretStr | None = None
    langfuse_public_key: str | None = None
    langfuse_secret_key: SecretStr | None = None
    langfuse_host: str = "https://cloud.langfuse.com"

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
