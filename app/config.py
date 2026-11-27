from functools import lru_cache

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "AI Link Analysis API"
    llm_provider: str = "gemini"
    llm_model: str = "gemini-3.5-flash-lite"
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
    llm_max_output_tokens: int = 8_192
    llm_max_retries: int = 2
    llm_timeout_seconds: float = 60.0
    fetch_timeout_seconds: float = 15.0
    max_response_bytes: int = 2_000_000
    max_redirects: int = 3
    max_content_tokens: int = 5_500
    cache_ttl_seconds: int = 900
    log_level: str = "INFO"
    allowed_ports: tuple[int, ...] = (80, 443)
    pricing_as_of: str = "2026-11-21"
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
