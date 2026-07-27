from __future__ import annotations

from typing import Any, Literal, TypedDict

from pydantic import BaseModel, Field


class HotspotCn(TypedDict, total=False):
    title: str
    summary: str
    hot_reason: str


class SourceMetadata(TypedDict, total=False):
    source_evidence: str
    source_confidence: float
    grounding_sources: list[dict[str, str]]
    ranking_source_rank: int
    tweet_count: int
    posts: int
    views: int


class HotdataRecord(TypedDict, total=False):
    post_id: str
    platform: str
    source_platform: str
    source_type: str
    market: str
    title: str
    summary: str
    source_content: str
    source_url: str
    source_name: str
    category: str
    hot_score: float
    date_posted: str
    hotspot_cn: HotspotCn
    hotspot_cn_status: str
    content_type: str
    source_metadata: SourceMetadata
    ad_material_elements: dict[str, Any]
    ad_material_elements_cn: dict[str, Any]
    ad_material_elements_status: str
    ad_material_elements_cn_status: str
    production_status: str


class HotdataRecordModel(BaseModel):
    post_id: str | None = None
    platform: str | None = None
    source_platform: str | None = None
    source_type: str | None = None
    market: str | None = None
    title: str | None = None
    summary: str | None = None
    source_content: str | None = None
    source_url: str | None = None
    source_name: str | None = None
    category: str | None = None
    hot_score: float | None = None
    date_posted: str | None = None
    hotspot_cn: dict[str, Any] | None = None
    hotspot_cn_status: str | None = None
    content_type: str | None = None
    source_metadata: dict[str, Any] | None = None
    ad_material_elements: dict[str, Any] | None = None
    ad_material_elements_cn: dict[str, Any] | None = None
    ad_material_elements_status: str | None = None
    ad_material_elements_cn_status: str | None = None
    production_status: str | None = None

    class Config:
        extra = "allow"


def normalize_hotdata_record(record: dict[str, Any]) -> HotdataRecord:
    model = HotdataRecordModel(**record)
    if hasattr(model, "model_dump"):
        return model.model_dump(exclude_none=True)
    return model.dict(exclude_none=True)


class HotdataWarning(BaseModel):
    stage: str
    message: str
    platform: str | None = None
    post_id: str | None = None
    recoverable: bool = True
    detail: str | None = None

    def as_message(self) -> str:
        prefix_parts = [self.stage]
        if self.platform:
            prefix_parts.append(self.platform)
        if self.post_id:
            prefix_parts.append(self.post_id)
        prefix = "/".join(prefix_parts)
        return f"{prefix}: {self.message}" if prefix else self.message


class EnrichmentTaskState(BaseModel):
    status: Literal["queued", "running", "completed", "failed"] = "queued"
    started_at: str | None = None
    finished_at: str | None = None
    warnings: list[str] = Field(default_factory=list)
    error: str | None = None
