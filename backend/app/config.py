from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    log_level: str = "INFO"
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])

    # Database
    database_url: str = (
        "postgresql+asyncpg://storyverse:storyverse_dev_password@localhost:5432/storyverse"
    )

    # AI Provider
    llm_provider: str = "mock"
    llm_api_key: str = ""
    llm_model: str = "gpt-4o-mini"
    llm_base_url: str = "https://api.openai.com/v1"
    summary_model: str = "gpt-4o-mini"
    max_output_tokens: int = 900
    context_token_budget: int = 3500
    request_timeout_seconds: int = 45

    # Tiered Memory
    recent_message_window: int = 10
    summary_trigger_threshold: int = 8

    # Concurrency & Safety
    turn_reservation_ttl_seconds: int = 90
    max_user_message_chars: int = 2000

    # Optional pricing (USD per 1M tokens; 0.0 means unconfigured/free)
    input_cost_per_1m: float = 0.0
    output_cost_per_1m: float = 0.0
    summary_input_cost_per_1m: float = 0.0
    summary_output_cost_per_1m: float = 0.0


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
