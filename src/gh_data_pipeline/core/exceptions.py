
# src/gh_data_pipeline/core/exceptions.py

from __future__ import annotations

from datetime import datetime
from typing import Any


# ---------------------------------------------------------
# Base application exception
# ---------------------------------------------------------

class BaseExceptionError(Exception):
    """
    Base exception for the GitHub data pipeline.

    All application-specific exceptions inherit from this class.
    """

    DEFAULT_CODE = "APPLICATION_ERROR"

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)

        self._message = message
        self._code = code or self.DEFAULT_CODE
        self._details = dict(details) if details is not None else {}

    @property
    def message(self) -> str:
        return self._message

    @property
    def code(self) -> str:
        return self._code

    @property
    def details(self) -> dict[str, Any]:
        return self._details.copy()

    def to_dict(self) -> dict[str, Any]:
        """Return a structured representation of the exception."""

        return {
            "type": type(self).__name__,
            "message": self.message,
            "code": self.code,
            "details": self.details,
        }

    def __str__(self) -> str:
        return (
            f"{self._message} "
            f"(code={self._code}, details={self._details})"
        )


# ---------------------------------------------------------
# External API exceptions
# ---------------------------------------------------------

class ExternalAPIError(BaseExceptionError):
    """Base class for external API-related errors."""

    DEFAULT_CODE = "EXTERNAL_API_ERROR"


class GitHubAPIError(ExternalAPIError):
    """
    Raised for GitHub API HTTP errors that are not handled
    by a more specific exception.
    """

    DEFAULT_CODE = "GITHUB_API_ERROR"

    def __init__(
        self,
        status_code: int,
        message: str = "GitHub API request failed",
        **kwargs: Any,
    ) -> None:
        self.status_code = status_code

        details = kwargs.pop("details", None) or {}
        details = {
            **details,
            "status_code": status_code,
        }

        super().__init__(
            message=message,
            code=self.DEFAULT_CODE,
            details=details,
            **kwargs,
        )


# ---------------------------------------------------------
# GitHub rate-limit exception
# ---------------------------------------------------------

class RateLimitError(GitHubAPIError):
    """Raised when GitHub API rate limits are exceeded."""

    DEFAULT_CODE = "RATE_LIMIT_EXCEEDED"

    def __init__(
        self,
        status_code: int,
        retry_after: int | None = None,
        reset_at: datetime | None = None,
    ) -> None:
        self.retry_after = retry_after
        self.reset_at = reset_at

        super().__init__(
            status_code=status_code,
            message="GitHub API rate limit exceeded.",
        )

        self._code = self.DEFAULT_CODE

        self._details.update(
            {
                "retry_after": retry_after,
                "reset_at": (
                    reset_at.isoformat()
                    if reset_at is not None
                    else None
                ),
            }
        )


# ---------------------------------------------------------
# Resource exceptions
# ---------------------------------------------------------

class NotFoundError(ExternalAPIError):
    """Raised when a requested resource is not found."""

    DEFAULT_CODE = "NOT_FOUND"

    def __init__(
        self,
        resource: str | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(
            message=f"{resource or 'Resource'} not found",
            code=self.DEFAULT_CODE,
            details={"resource": resource},
            **kwargs,
        )


# ---------------------------------------------------------
# Network exceptions
# ---------------------------------------------------------

class APITimeoutError(ExternalAPIError):
    """Raised when an API request times out."""

    DEFAULT_CODE = "TIMEOUT"

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(
            message="GitHub API request timed out",
            code=self.DEFAULT_CODE,
            **kwargs,
        )


class NetworkError(ExternalAPIError):
    """Raised for network-related issues."""

    DEFAULT_CODE = "NETWORK_ERROR"

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(
            message="Network error while calling GitHub API",
            code=self.DEFAULT_CODE,
            **kwargs,
        )