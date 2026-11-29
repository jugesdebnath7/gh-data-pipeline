# src/gh_data_pipeline/ingestion/github/client.py

from __future__ import annotations

import logging
import httpx

from src.gh_data_pipeline.config.settings import Settings
from src.gh_data_pipeline.core.exceptions import (
    APITimeoutError,
    GitHubAPIError,
    RateLimitError,
    NetworkError,
    NotFoundError,
)
from gh_data_pipeline.core.types import JSON, HTTPMethod


logger = logging.getLogger(__name__)


class GitHubClient:
    def __init__(
        self, 
        settings: Settings
    ) -> None:
        self._settings = settings

        self._client = httpx.Client(
            base_url=str(self._settings.github.base_url),
            
        )
    