from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class AiPublicTrendSource(BaseModel):
    name: str = Field(default="")
    type: str = Field(default="google_search_grounding")
    url: str = Field(default="")
    publisher: str = Field(default="")
    retrieved_at: str | None = None
    evidence: str = Field(default="")


class AiPublicTrendItem(BaseModel):
    platform: str = Field(default="other")
    country: str = Field(default="")
    rank: int | None = None
    title: str = Field(default="")
    summary: str = Field(default="")
    hot_score: float = Field(default=0)
    confidence: float = Field(default=0)
    published_at: str | None = None
    source: AiPublicTrendSource = Field(default_factory=AiPublicTrendSource)
    raw: dict[str, Any] = Field(default_factory=dict)
