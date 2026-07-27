from __future__ import annotations

from typing import Any


def _text(value: Any) -> str:
    return str(value or "").strip()


def _infer_source_confidence(
    *,
    source_type: str,
    source_platform: str,
    source_name: str,
    source_metadata: dict[str, Any],
) -> float | None:
    existing = source_metadata.get("source_confidence")
    try:
        if existing is not None and existing != "":
            value = float(existing)
            if 0.0 <= value <= 1.0:
                return value
    except (TypeError, ValueError):
        pass

    normalized_source_type = _text(source_type).lower()
    normalized_platform = _text(source_platform).lower()
    normalized_source_name = _text(source_name).lower()

    if normalized_source_type == "news":
        return 0.8
    if normalized_source_type == "social":
        return 0.6
    if normalized_source_type == "ai_public":
        if normalized_platform in {"google"} or "google trends" in normalized_source_name:
            return 0.8
    return None


def build_unified_record(
    *,
    rank: int,
    market: str,
    source_type: str,
    platform: str,
    source_platform: str,
    post_id: str,
    url: str,
    source_url: str,
    date_posted: str | None,
    source_name: str,
    title: str,
    summary: str,
    source_content: str,
    category: str,
    hot_score: float,
    hashtags: list[str] | None = None,
    ad_material_elements: dict[str, Any] | None = None,
    creative_reference_elements: dict[str, Any] | None = None,
    source_metadata: dict[str, Any] | None = None,
    extra_fields: dict[str, Any] | None = None,
) -> dict[str, Any]:
    normalized_source_metadata = dict(source_metadata or {})
    source_confidence = _infer_source_confidence(
        source_type=source_type,
        source_platform=source_platform,
        source_name=source_name,
        source_metadata=normalized_source_metadata,
    )
    if source_confidence is not None and not normalized_source_metadata.get("source_confidence"):
        normalized_source_metadata["source_confidence"] = source_confidence

    record = {
        "rank": rank,
        "market": market,
        "source_type": source_type,
        "platform": platform,
        "source_platform": source_platform,
        "post_id": post_id,
        "url": url,
        "source_url": source_url or url,
        "date_posted": date_posted,
        "hashtags": hashtags or [],
        "source_name": source_name,
        "title": _text(title),
        "summary": _text(summary),
        "source_content": _text(source_content),
        "category": category,
        "hot_score": hot_score,
        "ad_material_elements": ad_material_elements or {},
        "creative_reference_elements": creative_reference_elements or {},
        "source_metadata": normalized_source_metadata,
    }
    if source_confidence is not None:
        record["source_confidence"] = source_confidence
    if extra_fields:
        record.update(extra_fields)
    return record
