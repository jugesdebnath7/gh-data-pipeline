# src/gh_data_pipeline/core/models.py

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class FrozenModel(BaseModel):
    """Base model for immutable application data."""

    model_config = ConfigDict(
        frozen=True,
        validate_default=True,
    )