# src/gh_data_pipeline/ingestion/github/client.py

from __future__ import annotations

import logging

from types import TracebackType
from typing import Any, Self

import httpx

from gh_data_pipeline.config.settings import Settings
from gh_data_pipeline.core.exceptions import (
    APITimeoutError,
    GitHubAPIError,
    NetworkError,
    NotFoundError,
)
from gh_data_pipeline.core.types import JSON, HTTPMethod
from gh_data_pipeline.ingestion.github.rate_limit import (
    GitHubRateLimitHandler,
)
from gh_data_pipeline.ingestion.github.retry import (
    RetryHandler,
)


logger = logging.getLogger(__name__)


class GitHubClient:
    """
    HTTP client for interacting with the GitHub REST API.

    Responsibilities:
        - Manage HTTP connections.
        - Apply GitHub-specific request headers.
        - Inject authentication when configured.
        - Translate network failures into application exceptions.
        - Delegate rate-limit detection.
        - Delegate retry execution.
        - Handle HTTP errors.
        - Parse API responses.

    Supports context manager usage.
    """

    RETRYABLE_METHODS = frozenset({
        "GET",
        "PUT",
        "DELETE",
    })

    def __init__(
        self,
        settings: Settings,
        *,
        retry_handler: RetryHandler | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        """
        Initialize the GitHub API client.

        Args:
            settings: Application configuration.
            retry_handler: Optional retry handler for dependency injection.
            client: Optional HTTP client for dependency injection and testing.
        """

        self._settings = settings

        self._retry_handler = (
            retry_handler
            if retry_handler is not None
            else RetryHandler(config=settings.retry)
        )

        self._client = (
            client
            if client is not None
            else httpx.Client(
                base_url=str(settings.github.base_url),
                headers=self._build_headers(),
                follow_redirects=True,
                timeout=settings.http.timeout,
                transport=self._build_transport(),
            )
        )

        self._closed = False

        logger.debug("GitHub API client initialized.")

    # ---------------------------------------------------------
    # Configuration
    # ---------------------------------------------------------

    def _build_headers(self) -> dict[str, str]:
        """Build default GitHub API request headers."""

        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": self._settings.http.user_agent,
            "X-GitHub-Api-Version": self._settings.github.api_version,
        }

        token = self._settings.github.token_value

        if token:
            headers["Authorization"] = f"Bearer {token}"

        return headers

    def _build_transport(self) -> httpx.HTTPTransport:
        """Configure the underlying HTTP transport."""

        return httpx.HTTPTransport(
            retries=self._settings.http.retries,
        )

    # ---------------------------------------------------------
    # Retry policy
    # ---------------------------------------------------------

    @classmethod
    def _is_retryable_method(
        cls,
        method: HTTPMethod,
    ) -> bool:
        """Determine default retry eligibility based on HTTP method."""

        return method.upper() in cls.RETRYABLE_METHODS

    # ---------------------------------------------------------
    # HTTP error handling
    # ---------------------------------------------------------

    @staticmethod
    def _handle_http_error(
        response: httpx.Response,
        method: HTTPMethod,
        url: str,
    ) -> None:
        """Translate HTTP errors into application exceptions."""

        try:
            response.raise_for_status()

        except httpx.HTTPStatusError as exc:
            status_code = response.status_code

            logger.error(
                "GitHub API request failed: "
                "%s %s returned HTTP %s",
                method,
                url,
                status_code,
            )

            if status_code == httpx.codes.NOT_FOUND:
                raise NotFoundError(
                    resource=url,
                ) from exc

            raise GitHubAPIError(
                status_code=status_code,
                message=(
                    f"GitHub API request failed "
                    f"with status {status_code}"
                ),
            ) from exc

    # ---------------------------------------------------------
    # Response parsing
    # ---------------------------------------------------------

    @staticmethod
    def _parse_response(
        response: httpx.Response,
    ) -> JSON:
        """
        Parse a successful HTTP response.

        Returns None for empty responses and HTTP 204.
        """

        if (
            response.status_code == httpx.codes.NO_CONTENT
            or not response.content
        ):
            return None

        try:
            return response.json()

        except ValueError as exc:
            raise GitHubAPIError(
                status_code=response.status_code,
                message="GitHub returned an invalid JSON response.",
            ) from exc

    # ---------------------------------------------------------
    # Internal request execution
    # ---------------------------------------------------------

    def _execute_request(
        self,
        method: HTTPMethod,
        url: str,
        **kwargs: Any,
    ) -> JSON:
        """Execute a single HTTP request without application retries."""

        try:
            response = self._client.request(
                method,
                url,
                **kwargs,
            )

        except httpx.TimeoutException as exc:
            logger.warning(
                "GitHub request timed out: %s %s",
                method,
                url,
            )

            raise APITimeoutError() from exc

        except httpx.RequestError as exc:
            logger.error(
                "GitHub network request failed: %s %s",
                method,
                url,
            )

            raise NetworkError() from exc

        # Detect GitHub-specific rate limits first.
        GitHubRateLimitHandler.check(response)

        # Handle other HTTP errors.
        self._handle_http_error(
            response=response,
            method=method,
            url=url,
        )

        return self._parse_response(response)

    def _request(
        self,
        method: HTTPMethod,
        url: str,
        *,
        retryable: bool | None = None,
        **kwargs: Any,
    ) -> JSON:
        """
        Execute an HTTP request with application-level retries.

        Retry eligibility defaults to HTTP method semantics but
        can be explicitly overridden by the caller.
        """

        if self._closed:
            raise RuntimeError(
                "GitHubClient is closed."
            )

        should_retry = (
            self._is_retryable_method(method)
            if retryable is None
            else retryable
        )

        return self._retry_handler.execute(
            lambda: self._execute_request(
                method,
                url,
                **kwargs,
            ),
            retryable=should_retry,
        )

    # ---------------------------------------------------------
    # Public HTTP methods
    # ---------------------------------------------------------

    def get(
        self,
        url: str,
        **kwargs: Any,
    ) -> JSON:
        """Execute a GET request."""
        return self._request("GET", url, **kwargs)

    def post(
        self,
        url: str,
        **kwargs: Any,
    ) -> JSON:
        """Execute a POST request."""
        return self._request("POST", url, **kwargs)

    def patch(
        self,
        url: str,
        **kwargs: Any,
    ) -> JSON:
        """Execute a PATCH request."""
        return self._request("PATCH", url, **kwargs)

    def put(
        self,
        url: str,
        **kwargs: Any,
    ) -> JSON:
        """Execute a PUT request."""
        return self._request("PUT", url, **kwargs)

    def delete(
        self,
        url: str,
        **kwargs: Any,
    ) -> JSON:
        """Execute a DELETE request."""
        return self._request("DELETE", url, **kwargs)

    # ---------------------------------------------------------
    # Resource management
    # ---------------------------------------------------------

    def close(self) -> None:
        """Close the underlying HTTP connection pool."""

        if self._closed:
            return

        self._client.close()
        self._closed = True

        logger.debug("GitHub API client closed.")

    def __enter__(self) -> Self:
        """Enter the context manager."""

        if self._closed:
            raise RuntimeError(
                "Cannot enter a closed GitHubClient."
            )

        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        """Close resources when leaving the context manager."""

        self.close()
