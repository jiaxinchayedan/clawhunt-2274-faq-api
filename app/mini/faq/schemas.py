"""Read models for the FAQ service layer."""

from __future__ import annotations

from pydantic import BaseModel, Field


class FeedbackIn(BaseModel):
    helpful: bool
    reason: str | None = Field(default=None, max_length=32)
