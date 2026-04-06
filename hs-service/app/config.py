"""
Application configuration.

All settings are loaded from environment variables.
No hardcoded credentials or environment-specific defaults beyond dev convenience.
"""

from functools import lru_cache
from typing import Optional

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """
    Central settings object.
    Loaded once at startup via get_settings().
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_env: str = Field(default="development")
    app_secret_key: str = Field(default="changeme-in-production")
    log_level: str = Field(default="INFO")

    # Database — async URL for SQLAlchemy runtime
    database_url: str = Field(
        default="postgresql+asyncpg://hs_user:hs_secret@localhost:5432/hs_codes"
    )

    # Database — sync URL for Alembic migrations only
    database_url_sync: str = Field(
        default="postgresql://hs_user:hs_secret@localhost:5432/hs_codes"
    )

    # nopCommerce integration
    nop_integration_api_key: str = Field(default="nop-dev-key")
    nop_base_url: str = Field(default="http://localhost:5000")

    # Classification engine
    max_candidates: int = Field(default=5, ge=1, le=20)

    # Rule engine thresholds
    # Candidates with net_score below this are discarded before normalization.
    # Raise to require stronger matches; lower to surface more weak candidates.
    engine_min_raw_score: float = Field(default=0.3, ge=0.0, le=10.0)

    # Partial match minimum token coverage (0.0–1.0)
    # Only applies to keywords with >=2 tokens.
    engine_partial_match_threshold: float = Field(default=0.6, ge=0.0, le=1.0)

    # LLM integration (Phase 2+ — empty means disabled)
    ollama_base_url: Optional[str] = Field(default=None)
    ollama_model: Optional[str] = Field(default=None)

    @property
    def is_development(self) -> bool:
        return self.app_env == "development"

    @property
    def llm_enabled(self) -> bool:
        return bool(self.ollama_base_url and self.ollama_model)


@lru_cache()
def get_settings() -> Settings:
    """
    Returns the cached settings instance.
    Use this everywhere instead of constructing Settings() directly.
    """
    return Settings()
