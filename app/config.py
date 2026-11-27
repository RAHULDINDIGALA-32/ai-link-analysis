from functools import lru_cache
from typing import Literal

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "AI Link Analysis API"
    llm_provider: str = "groq"
    llm_model: str = "openai/gpt-oss-20b"
    llm_pricing_tier: Literal["free_tier", "paid_tier"] = "free_tier"
    gemini_api_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "GEMINI_API_KEY", "GOOGLE_API_KEY", "GOOGLE_GEMINI_API_KEY"
        ),
    )
    groq_api_key: str | None = None
    openrouter_api_key: str | None = None
    openrouter_http_referer: str | None = None
    openrouter_app_name: str = "AI Link Analysis"
    # The default keeps prompt + completion requests below common free-tier TPM limits.
    # Increase only after checking the selected provider/model quota.
    llm_max_output_tokens: int = 4_096
    llm_max_retries: int = 2
    llm_timeout_seconds: float = 60.0
    fetch_timeout_seconds: float = 15.0
    max_response_bytes: int = 2_000_000
    max_redirects: int = 3
    max_content_tokens: int = 5_500
    cache_ttl_seconds: int = 900
    rate_limit_per_minute: int = 10
    log_level: str = "INFO"
    allowed_ports: tuple[int, ...] = (80, 443)
    pricing_as_of: str = "2026-11-27"
    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="",
        extra="ignore",
        case_sensitive=False,
        populate_by_name=True,
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
