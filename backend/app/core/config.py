"""Application configuration via environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_ENV = Path(__file__).resolve().parents[3] / ".env"
BACKEND_ENV = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    """Typed application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=[str(ROOT_ENV), str(BACKEND_ENV)],
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_name: str = "RamAIn Growth Engine"
    app_env: str = "development"
    debug: bool = True
    secret_key: str = "dev-insecure-secret-change-in-production"
    allowed_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    access_token_expire_minutes: int = 60 * 24 * 7  # 7 days
    integration_test_mode: bool = False

    # Database
    database_url: str = "sqlite+aiosqlite:///./ramain_dev.db"
    database_sync_url: str = "sqlite:///./ramain_dev.db"

    # Supabase
    supabase_url: str = ""
    supabase_anon_key: str = ""
    supabase_service_role_key: str = ""
    supabase_jwt_secret: str = ""

    # Optional LLM enhancement
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"

    # Apollo
    apollo_api_key: str = ""
    apollo_daily_credit_limit: int = 50

    # Clay
    clay_webhook_url: str = ""
    clay_webhook_secret: str = ""

    # HubSpot
    hubspot_access_token: str = ""
    hubspot_portal_id: str = ""
    hubspot_auto_sync: bool = False

    # n8n
    n8n_webhook_base_url: str = ""
    n8n_webhook_secret: str = ""
    n8n_api_key: str = ""

    # PostHog
    posthog_api_key: str = ""
    posthog_host: str = "https://us.i.posthog.com"

    # Authorized Email & Calendar Providers
    email_provider: str = "none"  # none | mock | gmail | smtp
    email_from_address: str = "growth@ramain.ai"
    email_from_name: str = "RamAIn Growth Team"
    gmail_oauth_client_id: str = ""
    gmail_oauth_client_secret: str = ""
    gmail_oauth_refresh_token: str = ""
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_use_tls: bool = True
    calendar_provider: str = "manual"  # manual | google_calendar

    # Research crawler & durable worker
    research_user_agent: str = "RamAInGrowthResearchBot/1.0 (+https://ramain.ai/research-bot)"
    research_request_timeout_seconds: int = 12
    research_max_pages_per_company: int = 8
    research_respect_robots_txt: bool = True
    research_enable_playwright: bool = False
    playwright_chromium_executable_path: str = ""
    enable_research_worker: bool = True
    research_worker_poll_seconds: int = 2

    # Optional multi-source web search providers (paid/free-tier APIs; disabled safely when unset)
    brave_search_api_key: str = ""
    google_cse_api_key: str = ""
    google_cse_cx: str = ""
    research_enable_web_search: bool = True
    research_max_search_queries: int = 6
    research_max_results_per_query: int = 5

    # SEC EDGAR (free official US public company filings API; requires descriptive User-Agent)
    sec_edgar_user_agent: str = "RamAInGrowthEngine research@ramain.ai"

    @property
    def cors_origins(self) -> List[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    def validate_production_secrets(self) -> None:
        if self.app_env.lower() == "production":
            if not self.secret_key or self.secret_key in {
                "dev-insecure-secret-change-in-production",
                "change-me-to-a-long-random-string-in-production",
            }:
                raise RuntimeError("SECRET_KEY must be set to a strong unique value in production")
            if len(self.secret_key) < 32:
                raise RuntimeError("SECRET_KEY must be at least 32 characters in production")


@lru_cache
def get_settings() -> Settings:
    return Settings()
