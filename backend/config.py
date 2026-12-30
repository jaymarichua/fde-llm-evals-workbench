"""Environment-driven application settings."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ProviderName = Literal["mock", "openai"]


class Settings(BaseSettings):
    """All runtime configuration. Every field maps to an upper-case environment variable."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    llm_provider: ProviderName = "mock"

    openai_api_key: SecretStr | None = None
    openai_model: str = "gpt-4.1-mini"
    openai_base_url: str | None = None
    openai_timeout_seconds: float = Field(default=30.0, gt=0)
    openai_max_retries: int = Field(default=2, ge=0)
    # Leave empty to omit the parameter, which reasoning-family models require.
    openai_temperature: float | None = 0.0
    openai_max_output_tokens: int = Field(default=800, gt=0)
    # Optional per-million-token rates. They take precedence over the built-in price table.
    openai_input_cost_per_1m: float | None = Field(default=None, ge=0)
    openai_output_cost_per_1m: float | None = Field(default=None, ge=0)
    judge_model: str | None = None

    default_prompt_version: str = "triage-v3"
    workbench_db_path: Path = Path("data/workbench.db")
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    frontend_dist: Path | None = None
    # When true the mock provider sleeps for its modelled latency, which makes the UI feel real.
    mock_simulate_latency: bool = False
    log_level: str = "INFO"

    @field_validator(
        "openai_api_key",
        "openai_base_url",
        "openai_temperature",
        "openai_input_cost_per_1m",
        "openai_output_cost_per_1m",
        "judge_model",
        "frontend_dist",
        mode="before",
    )
    @classmethod
    def _blank_is_unset(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
