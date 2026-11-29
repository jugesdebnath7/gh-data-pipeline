# src/gh_data_pipeline/config/settings.py

from __future__ import annotations

from functools import lru_cache
from math import isfinite
from typing import Literal, Self

from pydantic import (
    Field,
    HttpUrl,
    PostgresDsn,
    SecretStr,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict

from gh_data_pipeline.core.models import FrozenModel


# ---------------------------------------------------------
# Database settings
# ---------------------------------------------------------

class DatabaseSettings(FrozenModel):
    """Database connection and connection-pool configuration."""

    url: PostgresDsn = Field(
        ...,
        description="PostgreSQL connection URL.",
    )

    pool_recycle: int = Field(
        default=1800,
        gt=0,
    )

    pool_size: int = Field(
        default=5,
        ge=1,
    )

    pool_timeout: float = Field(
        default=30.0,
        gt=0,
    )

    max_overflow: int = Field(
        default=10,
        ge=0,
    )

    @field_validator("pool_timeout")
    @classmethod
    def validate_pool_timeout(cls, value: float) -> float:
        if not isfinite(value):
            raise ValueError(
                "Database pool timeout must be finite."
            )

        return value

    @property
    def dsn(self) -> str:
        """Return the database URL as a string."""
        return str(self.url)


# ---------------------------------------------------------
# HTTP settings
# ---------------------------------------------------------

class HttpSettings(FrozenModel):
    """HTTP client, timeout, and connection-pool configuration."""

    timeout: float = Field(
        default=10.0,
        ge=1,
        le=60,
        description="Default HTTP request timeout in seconds.",
    )

    connect_timeout: float | None = Field(
        default=None,
        gt=0,
        description="Connection establishment timeout.",
    )

    read_timeout: float | None = Field(
        default=None,
        gt=0,
        description="Response read timeout.",
    )

    write_timeout: float | None = Field(
        default=None,
        gt=0,
        description="Request write timeout.",
    )

    pool_timeout: float | None = Field(
        default=None,
        gt=0,
        description="HTTP connection-pool acquisition timeout.",
    )

    retries: int = Field(
        default=0,
        ge=0,
        le=10,
        description="Low-level HTTP transport connection retries.",
    )

    max_connections: int = Field(
        default=20,
        ge=1,
    )

    max_keepalive_connections: int = Field(
        default=10,
        ge=0,
    )

    keepalive_expiry: float = Field(
        default=5.0,
        gt=0,
    )

    user_agent: str = Field(
        default="gh-data-pipeline",
        min_length=1,
        max_length=255,
    )

    @field_validator(
        "timeout",
        "connect_timeout",
        "read_timeout",
        "write_timeout",
        "pool_timeout",
        "keepalive_expiry",
    )
    @classmethod
    def validate_finite_timeouts(
        cls,
        value: float | None,
    ) -> float | None:
        if value is not None and not isfinite(value):
            raise ValueError(
                "HTTP timeout values must be finite."
            )

        return value

    @field_validator("user_agent")
    @classmethod
    def validate_user_agent(cls, value: str) -> str:
        value = value.strip()

        if not value:
            raise ValueError(
                "User-Agent cannot be empty."
            )

        return value

    @model_validator(mode="after")
    def validate_connection_pool(self) -> Self:
        if (
            self.max_keepalive_connections
            > self.max_connections
        ):
            raise ValueError(
                "max_keepalive_connections cannot exceed "
                "max_connections."
            )

        return self


# ---------------------------------------------------------
# HTTP retry settings
# ---------------------------------------------------------

class RetrySettings(FrozenModel):
    """Application-level HTTP retry configuration."""

    max_attempts: int = Field(
        default=3,
        ge=1,
        le=10,
    )

    base_delay: float = Field(
        default=1.0,
        ge=0,
    )

    max_delay: float = Field(
        default=60.0,
        gt=0,
    )

    exponential_base: float = Field(
        default=2.0,
        ge=1,
    )

    jitter: bool = True

    max_rate_limit_wait: float = Field(
        default=300.0,
        ge=0,
    )

    @field_validator(
        "base_delay",
        "max_delay",
        "exponential_base",
        "max_rate_limit_wait",
    )
    @classmethod
    def validate_finite_values(cls, value: float) -> float:
        if not isfinite(value):
            raise ValueError(
                "Retry configuration values must be finite."
            )

        return value

    @model_validator(mode="after")
    def validate_delays(self) -> Self:
        if self.max_delay < self.base_delay:
            raise ValueError(
                "max_delay must be greater than or equal "
                "to base_delay."
            )

        return self


# ---------------------------------------------------------
# GitHub settings
# ---------------------------------------------------------

class GitHubSettings(FrozenModel):
    """GitHub REST API configuration."""

    token: SecretStr | None = Field(
        default=None,
        description="GitHub personal access token.",
    )

    base_url: HttpUrl = Field(
        default="https://api.github.com",
        description="GitHub REST API base URL.",
    )

    api_version: str = Field(
        default="2022-11-28",
        pattern=r"^\d{4}-\d{2}-\d{2}$",
    )

    @property
    def token_value(self) -> str | None:
        """Return the unwrapped GitHub token."""

        if self.token is None:
            return None

        return self.token.get_secret_value()


# ---------------------------------------------------------
# Pagination settings
# ---------------------------------------------------------

class PaginationSettings(FrozenModel):
    """API pagination and ingestion limits."""

    page_size: int = Field(
        default=100,
        ge=1,
        le=100,
    )

    max_pages: int = Field(
        default=100,
        ge=1,
    )

    max_items: int | None = Field(
        default=None,
        ge=1,
    )


# ---------------------------------------------------------
# Logging settings
# ---------------------------------------------------------

class LoggingSettings(FrozenModel):
    """Application logging configuration."""

    format: Literal[
        "text",
        "json",
    ] = "text"

    include_timestamp: bool = True

    include_logger_name: bool = True

    include_request_id: bool = True


# ---------------------------------------------------------
# Security settings
# ---------------------------------------------------------

class SecuritySettings(FrozenModel):
    """Application security configuration."""

    redact_secrets: bool = True

    allow_insecure_http: bool = False


# ---------------------------------------------------------
# Observability settings
# ---------------------------------------------------------

class ObservabilitySettings(FrozenModel):
    """Application metrics and tracing configuration."""

    metrics_enabled: bool = False

    tracing_enabled: bool = False

    service_name: str = Field(
        default="gh-data-pipeline",
        min_length=1,
        max_length=100,
    )

    @field_validator("service_name")
    @classmethod
    def validate_service_name(cls, value: str) -> str:
        value = value.strip()

        if not value:
            raise ValueError(
                "Service name cannot be empty."
            )

        return value


# ---------------------------------------------------------
# Runtime settings
# ---------------------------------------------------------

class RuntimeSettings(FrozenModel):
    """Application execution and shutdown configuration."""

    workers: int = Field(
        default=4,
        ge=1,
        le=32,
    )

    shutdown_timeout: float = Field(
        default=30.0,
        gt=0,
    )

    graceful_shutdown: bool = True

    @field_validator("shutdown_timeout")
    @classmethod
    def validate_shutdown_timeout(
        cls,
        value: float,
    ) -> float:
        if not isfinite(value):
            raise ValueError(
                "Shutdown timeout must be finite."
            )

        return value


# ---------------------------------------------------------
# Application settings
# ---------------------------------------------------------

class Settings(BaseSettings):
    """Central application configuration."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_nested_delimiter="__",
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
        validate_default=True,
    )

    env: Literal[
        "development",
        "staging",
        "production",
    ] = "development"

    log_level: Literal[
        "DEBUG",
        "INFO",
        "WARNING",
        "ERROR",
        "CRITICAL",
    ] = "INFO"

    database: DatabaseSettings

    http: HttpSettings = Field(
        default_factory=HttpSettings,
    )

    retry: RetrySettings = Field(
        default_factory=RetrySettings,
    )

    github: GitHubSettings = Field(
        default_factory=GitHubSettings,
    )

    pagination: PaginationSettings = Field(
        default_factory=PaginationSettings,
    )

    logging: LoggingSettings = Field(
        default_factory=LoggingSettings,
    )

    security: SecuritySettings = Field(
        default_factory=SecuritySettings,
    )

    observability: ObservabilitySettings = Field(
        default_factory=ObservabilitySettings,
    )

    runtime: RuntimeSettings = Field(
        default_factory=RuntimeSettings,
    )

    @model_validator(mode="after")
    def validate_security(self) -> Self:
        if (
            self.github.base_url.scheme != "https"
            and not self.security.allow_insecure_http
        ):
            raise ValueError(
                "GitHub API must use HTTPS unless "
                "allow_insecure_http is enabled."
            )

        return self


# ---------------------------------------------------------
# Global settings access
# ---------------------------------------------------------

@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the cached application settings instance."""

    return Settings()