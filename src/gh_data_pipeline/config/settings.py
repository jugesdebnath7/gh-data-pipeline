# src/gh_data_pipeline/config/settings.py

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from pydantic import (
    BaseModel,
    Field, 
    field_validator,
    HttpUrl, 
    PostgresDsn,
    SecretStr,
)
from typing import Optional, Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


# Database settings 
class DatabaseSettings(BaseModel):
    url: PostgresDsn = Field(..., description="Postgres connection URL")
    pool_recycle: int = Field(default=1800, gt=0)
    pool_size: int = Field(default=5, ge=1)
    pool_timeout: float = Field(default=30.0, gt=0)
    max_overflow: int = Field(default=10, ge=0)

    @property
    def dsn(self) -> str:
        return str(self.url)


# Http settings
class HttpSettings(BaseModel):
    timeout: float = Field(default=10.0, ge=1, le=60)
    retries: int = Field(default=3, ge=0, le=10)
    user_agent: str = "gh-data-pipeline"


# GitHub settings
class GitHubSettings(BaseModel):
    token: Optional[SecretStr] = None
    base_url: HttpUrl = "https://api.github.com"
    api_version: str = "22-11-2022"

    @property
    def token_value(self) -> Optional[str]:
        return self.token.get_secret_value() if self.token else None


# Main settings
class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_nested_delimiter="__",
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
    )

    # Environment
    env: Literal[
        "development", 
        "staging", 
        "production"
    ] = "development"

    # Logging
    log_level: Literal[
        "DEBUG", 
        "INFO", 
        "WARNING", 
        "ERROR", 
        "CRITICAL"
    ] = "DEBUG"

    # Database
    database: DatabaseSettings = Field(...)

    # Https
    http: HttpSettings = Field(default_factory=HttpSettings)

    # GitHub 
    github: GitHubSettings = Field(default_factory=GitHubSettings)


# Global singleton access
@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()