# src/gh_data_pipeline/ingestion/github/retry.py

from __future__ import annotations

import logging
import random
import time

from datetime import datetime, timezone
from typing import Callable, TypeVar

from gh_data_pipeline.config.settings import (
    RetrySettings,
    get_settings,
)
from gh_data_pipeline.core.exceptions import (
    APITimeoutError,
    GitHubAPIError,
    NetworkError,
    RateLimitError,
)


logger = logging.getLogger(__name__)

T = TypeVar("T")


class RetryHandler:
    """
    Execute operations with bounded retry behavior.

    Responsibilities:
        - Retry transient network failures.
        - Retry request timeouts.
        - Retry temporary GitHub server errors.
        - Handle GitHub rate-limit delays.
        - Apply exponential backoff and jitter.
        - Enforce maximum retry attempts.

    This handler does not perform HTTP requests directly.
    """

    RETRYABLE_EXCEPTIONS = (
        APITimeoutError,
        NetworkError,
    )

    RETRYABLE_STATUS_CODES = frozenset({
        500,
        502,
        503,
        504,
    })

    def __init__(
        self,
        config: RetrySettings | None = None,
        *,
        sleep: Callable[[float], None] = time.sleep,
        random_uniform: Callable[[float, float], float] = random.uniform,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        """
        Initialize the retry handler.

        Args:
            config: Retry settings. Defaults to application settings.
            sleep: Injectable sleep function for testing.
            random_uniform: Injectable random function for testing.
            clock: Injectable UTC clock for testing.
        """

        self._config = (
            config
            if config is not None
            else get_settings().retry
        )

        self._sleep = sleep
        self._random_uniform = random_uniform
        self._clock = clock

    # ---------------------------------------------------------
    # Retry decision
    # ---------------------------------------------------------

    @classmethod
    def _is_retryable(
        cls,
        exc: Exception,
    ) -> bool:
        """Determine whether an exception is eligible for retry."""

        if isinstance(exc, RateLimitError):
            return True

        if isinstance(exc, cls.RETRYABLE_EXCEPTIONS):
            return True

        if isinstance(exc, GitHubAPIError):
            return exc.status_code in cls.RETRYABLE_STATUS_CODES

        return False

    # ---------------------------------------------------------
    # Backoff calculation
    # ---------------------------------------------------------

    def _calculate_delay(
        self,
        attempt: int,
    ) -> float:
        """Calculate exponential backoff with optional full jitter."""

        delay = min(
            self._config.base_delay
            * self._config.exponential_base ** (attempt - 1),
            self._config.max_delay,
        )

        if self._config.jitter and delay > 0:
            delay = self._random_uniform(0.0, delay)

        return delay

    # ---------------------------------------------------------
    # Rate-limit handling
    # ---------------------------------------------------------

    def _get_rate_limit_delay(
        self,
        exc: RateLimitError,
    ) -> float | None:
        """
        Determine the required rate-limit delay.

        Retry-After takes precedence over reset_at.
        """

        if exc.retry_after is not None:
            return float(exc.retry_after)

        if exc.reset_at is None:
            return None

        reset_at = exc.reset_at

        if reset_at.tzinfo is None or reset_at.utcoffset() is None:
            reset_at = reset_at.replace(
                tzinfo=timezone.utc
            )

        now = self._clock()

        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError(
                "Retry clock must return a timezone-aware datetime."
            )

        delay = (
            reset_at.astimezone(timezone.utc)
            - now.astimezone(timezone.utc)
        ).total_seconds()

        return max(0.0, delay)

    # ---------------------------------------------------------
    # Retry execution
    # ---------------------------------------------------------

    def execute(
        self,
        operation: Callable[[], T],
        *,
        retryable: bool,
    ) -> T:
        """
        Execute an operation with bounded retries.

        Args:
            operation: Callable representing an HTTP operation.
            retryable: Whether the operation is safe to retry.

        Returns:
            The successful operation result.

        Raises:
            The original exception when retries are exhausted,
            the operation is not retryable, or the required
            rate-limit wait exceeds the configured maximum.
        """

        if not retryable:
            return operation()

        for attempt in range(
            1,
            self._config.max_attempts + 1,
        ):
            try:
                return operation()

            except Exception as exc:
                if not self._is_retryable(exc):
                    raise

                if attempt >= self._config.max_attempts:
                    logger.error(
                        "Maximum retry attempts reached: %s",
                        self._config.max_attempts,
                    )
                    raise

                # Determine retry delay.
                if isinstance(exc, RateLimitError):
                    delay = self._get_rate_limit_delay(exc)

                    if delay is None:
                        delay = self._calculate_delay(attempt)

                    elif delay > self._config.max_rate_limit_wait:
                        logger.warning(
                            "Rate-limit wait %.2f seconds exceeds "
                            "configured maximum %.2f seconds.",
                            delay,
                            self._config.max_rate_limit_wait,
                        )
                        raise

                else:
                    delay = self._calculate_delay(attempt)

                logger.warning(
                    "Operation failed: %s. "
                    "Attempt %s/%s. Retrying in %.2f seconds.",
                    type(exc).__name__,
                    attempt,
                    self._config.max_attempts,
                    delay,
                )

                self._sleep(delay)

        raise RuntimeError(
            "Unexpected retry execution state."
        )