from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "AI Link Analysis API"
    llm_provider: str = "mock"
    llm_model: str = "mock-v1"
    gemini_api_key: str | None = None
    openai_api_key: str | None = None
    anthropic_api_key: str | None = None
    fetch_timeout_seconds: float = 15.0
    max_response_bytes: int = 2_000_000
    max_redirects: int = 3
    max_content_tokens: int = 5_500
    cache_ttl_seconds: int = 900
    log_level: str = "INFO"
    allowed_ports: tuple[int, ...] = (80, 443)
    pricing_as_of: str = "2026-11-21"
    model_config = SettingsConfigDict(env_file=".env", env_prefix="", extra="ignore", case_sensitive=False)


@lru_cache
def get_settings() -> Settings:
    return Settings()
