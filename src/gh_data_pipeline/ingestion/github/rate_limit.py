# src/gh_data_pipeline/ingestion/github/rate_limit.py

from __future__ import annotations

import logging

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import httpx

from pydantic import Field, field_validator

from gh_data_pipeline.core.exceptions import RateLimitError
from gh_data_pipeline.core.models import FrozenModel


logger = logging.getLogger(__name__)


# ---------------------------------------------------------
# Rate-limit information
# ---------------------------------------------------------

class RateLimitInfo(FrozenModel):
    """GitHub API rate-limit response information."""

    limit: int | None = Field(
        default=None,
        ge=0,
        description="Maximum number of requests in the current quota.",
    )

    remaining: int | None = Field(
        default=None,
        ge=0,
        description="Number of requests remaining.",
    )

    reset_at: datetime | None = Field(
        default=None,
        description="UTC timestamp when the primary limit resets.",
    )

    retry_after: int | None = Field(
        default=None,
        ge=0,
        description="Number of seconds to wait before retrying.",
    )

    is_primary: bool = False

    is_secondary: bool = False

    @field_validator("reset_at")
    @classmethod
    def normalize_reset_at(
        cls,
        value: datetime | None,
    ) -> datetime | None:
        """Normalize reset timestamp to UTC."""

        if value is None:
            return None

        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError(
                "reset_at must be timezone-aware."
            )

        return value.astimezone(timezone.utc)


# ---------------------------------------------------------
# GitHub rate-limit handler
# ---------------------------------------------------------

class GitHubRateLimitHandler:
    """
    Detect and interpret GitHub REST API rate-limit responses.

    Responsibilities:
        - Identify primary rate-limit exhaustion.
        - Identify secondary rate-limit responses.
        - Parse rate-limit response headers.
        - Raise RateLimitError when a rate limit is detected.

    Automatic retries are delegated to RetryHandler.
    """

    RATE_LIMIT_STATUS_CODES = frozenset({
        httpx.codes.FORBIDDEN,
        httpx.codes.TOO_MANY_REQUESTS,
    })

    SECONDARY_LIMIT_MESSAGES = (
        "secondary rate limit",
        "abuse detection",
    )

    # -----------------------------------------------------
    # Response parsing
    # -----------------------------------------------------

    @classmethod
    def parse(
        cls,
        response: httpx.Response,
    ) -> RateLimitInfo:
        """Parse GitHub rate-limit headers and response information."""

        headers = response.headers

        limit = cls._parse_int(
            headers.get("X-RateLimit-Limit")
        )

        remaining = cls._parse_int(
            headers.get("X-RateLimit-Remaining")
        )

        reset_timestamp = cls._parse_int(
            headers.get("X-RateLimit-Reset")
        )

        retry_after = cls._parse_retry_after(
            headers.get("Retry-After")
        )

        reset_at = cls._parse_reset_timestamp(
            reset_timestamp
        )

        is_rate_limit_response = (
            response.status_code in cls.RATE_LIMIT_STATUS_CODES
        )

        is_primary = (
            is_rate_limit_response
            and remaining == 0
        )

        is_secondary = (
            is_rate_limit_response
            and not is_primary
            and (
                retry_after is not None
                or cls._indicates_secondary_limit(response)
            )
        )

        return RateLimitInfo(
            limit=limit,
            remaining=remaining,
            reset_at=reset_at,
            retry_after=retry_after,
            is_primary=is_primary,
            is_secondary=is_secondary,
        )

    # -----------------------------------------------------
    # Header parsing
    # -----------------------------------------------------

    @staticmethod
    def _parse_int(
        value: str | None,
    ) -> int | None:
        """Safely parse an integer response header."""

        if value is None:
            return None

        try:
            return int(value)

        except ValueError:
            logger.warning(
                "Invalid integer in GitHub rate-limit header."
            )
            return None

    @staticmethod
    def _parse_reset_timestamp(
        timestamp: int | None,
    ) -> datetime | None:
        """Convert a Unix timestamp into a UTC datetime."""

        if timestamp is None:
            return None

        try:
            return datetime.fromtimestamp(
                timestamp,
                tz=timezone.utc,
            )

        except (ValueError, OverflowError, OSError):
            logger.warning(
                "Invalid GitHub rate-limit reset timestamp."
            )
            return None

    @staticmethod
    def _parse_retry_after(
        value: str | None,
    ) -> int | None:
        """Parse Retry-After as delay-seconds or an HTTP date."""

        if value is None:
            return None

        try:
            return max(0, int(value))

        except ValueError:
            pass

        try:
            retry_at = parsedate_to_datetime(value)

            if retry_at.tzinfo is None:
                retry_at = retry_at.replace(
                    tzinfo=timezone.utc
                )

            delay = (
                retry_at - datetime.now(timezone.utc)
            ).total_seconds()

            return max(0, int(delay + 0.999))

        except (TypeError, ValueError, OverflowError):
            logger.warning(
                "Invalid GitHub Retry-After header."
            )
            return None

    # -----------------------------------------------------
    # Secondary rate-limit detection
    # -----------------------------------------------------

    @classmethod
    def _indicates_secondary_limit(
        cls,
        response: httpx.Response,
    ) -> bool:
        """Inspect GitHub's error message for secondary-limit signals."""

        try:
            data = response.json()

        except ValueError:
            return False

        if not isinstance(data, dict):
            return False

        message = data.get("message")

        if not isinstance(message, str):
            return False

        message = message.casefold()

        return any(
            signal in message
            for signal in cls.SECONDARY_LIMIT_MESSAGES
        )

    # -----------------------------------------------------
    # Rate-limit checking
    # -----------------------------------------------------

    @classmethod
    def check(
        cls,
        response: httpx.Response,
    ) -> None:
        """
        Detect rate-limit responses and raise RateLimitError.

        Non-rate-limit responses are ignored.
        """

        if response.status_code not in cls.RATE_LIMIT_STATUS_CODES:
            return

        info = cls.parse(response)

        if not info.is_primary and not info.is_secondary:
            return

        logger.warning(
            "GitHub API rate limit detected: "
            "status=%s primary=%s secondary=%s "
            "remaining=%s reset_at=%s retry_after=%s",
            response.status_code,
            info.is_primary,
            info.is_secondary,
            info.remaining,
            info.reset_at,
            info.retry_after,
        )

        raise RateLimitError(
            status_code=response.status_code,
            retry_after=info.retry_after,
            reset_at=info.reset_at,
        )