from __future__ import annotations

import hashlib
import re
from typing import Any, Iterable

from core.analysis.schema import normalize_ad_elements
from core.processing.record_labels import annotate_record_labels
from core.processing.unified_record import build_unified_record
from core.trends.ai_public_schema import AiPublicTrendItem
from core.workflows.hot_topics import normalize_hot_topic


PLATFORM_LABELS = {
    "google": "Google",
    "x": "X",
    "twitter": "X",
    "tiktok": "TikTok",
    "facebook": "Facebook",
    "news": "News",
    "other": "Public Web",
}


def _safe_text(value: object) -> str:
    return str(value or "").strip()


def _source_confidence_for(platform: str, confidence: float) -> float:
    normalized = _normalize_platform(platform)
    if normalized == "google":
        return 0.8
    return round(float(confidence or 0), 3)


def _normalize_platform(platform: str) -> str:
    normalized = re.sub(r"[^a-z0-9_]+", "", platform.lower().strip())
    if normalized == "twitter":
        return "x"
    return normalized or "other"


def _stable_post_id(item: AiPublicTrendItem) -> str:
    raw_key = "|".join(
        (
            _normalize_platform(item.platform),
            _safe_text(item.country).upper(),
            _safe_text(item.title).lower(),
            _safe_text(item.source.url),
        )
    )
    digest = hashlib.sha1(raw_key.encode("utf-8")).hexdigest()[:12]
    return f"ai-public-{digest}"


def _ad_profile_for(item: AiPublicTrendItem, market: str) -> dict[str, Any]:
    platform = _normalize_platform(item.platform)
    label = PLATFORM_LABELS.get(platform, PLATFORM_LABELS["other"])
    title = _safe_text(item.title)
    summary = _safe_text(item.summary)
    source = item.source
    context = " ".join(part for part in (title, summary, source.evidence) if part)
    hot_keyword = title[:80] or f"{label} public trend"
    elements = {
        "market": market.upper(),
        "hot_keyword": hot_keyword,
        "context": f"{label} public trend signal: {context}",
        "emotion": "Timely attention and social curiosity",
        "target_group": "Mobile-first consumers in the selected market",
        "demand_type": "General Cash Loan",
        "pain_point": "Short-term cash needs around a current life or social moment",
        "hot_time_window": "Next 24-72 hours",
        "language_tone": "Local, practical, and compliant",
        "convert_incentive": "Fast application, transparent fees, flexible repayment",
        "content_form": "Social-native trend reaction creative",
        "user_budget_level": "Small-Medium",
        "taboo_keyword": "100% approved, no checking, free money, guaranteed loan, hidden fee",
        "spread_motivation": "Timely relevance from public trend signals",
    }
    raw_ad_elements = item.raw.get("ad_material_elements") if isinstance(item.raw, dict) else None
    if isinstance(raw_ad_elements, dict):
        for key, value in raw_ad_elements.items():
            if value is None:
                continue
            if isinstance(value, str) and not value.strip():
                continue
            elements[key] = value
        elements["market"] = market.upper()
        elements["context"] = elements.get("context") or f"{label} public trend signal: {context}"
    return normalize_ad_elements(elements, market.upper())


def trend_item_to_record(
    item: AiPublicTrendItem,
    rank: int,
    market: str,
    topic: str | None = None,
) -> dict[str, Any]:
    platform = _normalize_platform(item.platform)
    source = item.source
    source_name = _safe_text(source.publisher or source.name) or PLATFORM_LABELS.get(platform, "Public Web")
    source_url = _safe_text(source.url)
    source_content = " ".join(
        part
        for part in (
            item.title,
            item.summary,
            f"Platform: {PLATFORM_LABELS.get(platform, platform)}",
            f"Source: {source_name}",
            source.evidence,
        )
        if part
    )
    ad_elements = _ad_profile_for(item, market)
    source_confidence = _source_confidence_for(platform, float(item.confidence or 0))
    source_payload = {
        "source_name": source_name,
        "source_type": _safe_text(source.type) or "google_search_grounding",
        "source_url": source_url,
        "source_platform": platform,
        "source_publisher": _safe_text(source.publisher),
        "source_retrieved_at": source.retrieved_at,
        "source_evidence": _safe_text(source.evidence),
        "source_confidence": source_confidence,
        "original_rank": item.rank,
    }
    if isinstance(item.raw, dict):
        source_payload["discovery_method"] = _safe_text(item.raw.get("discovery_method"))
        source_payload["backfill_reason"] = _safe_text(item.raw.get("backfill_reason"))
        source_payload["ranking_source_rank"] = item.raw.get("ranking_source_rank")
        source_payload["evidence_level"] = _safe_text(item.raw.get("evidence_level"))
        source_payload["fallback_source_url"] = _safe_text(item.raw.get("fallback_source_url"))
        source_payload["fallback_source_title"] = _safe_text(item.raw.get("fallback_source_title"))
        source_payload["ranking_source_url"] = _safe_text(item.raw.get("ranking_source_url"))
        source_payload["trend_search_url"] = _safe_text(item.raw.get("trend_search_url"))
        source_payload["tweet_count"] = item.raw.get("tweet_count")
        source_payload["view_count"] = item.raw.get("view_count")
        source_payload["publish_count"] = item.raw.get("publish_count")
        source_payload["period_days"] = item.raw.get("period_days")
        source_payload["statistics_period"] = _safe_text(item.raw.get("statistics_period"))
        source_payload["ranking_snapshot_label"] = _safe_text(item.raw.get("ranking_snapshot_label"))
        source_payload["ranking_snapshot_key"] = _safe_text(item.raw.get("ranking_snapshot_key"))
        source_payload["ranking_snapshot_at"] = _safe_text(item.raw.get("ranking_snapshot_at"))
        source_payload["approx_traffic"] = _safe_text(item.raw.get("approx_traffic"))
        source_payload["google_trends_category_id"] = _safe_text(item.raw.get("google_trends_category_id"))
        source_payload["google_trends_category_label"] = _safe_text(item.raw.get("google_trends_category_label"))
        source_payload["picture"] = _safe_text(item.raw.get("picture"))
        source_payload["picture_source"] = _safe_text(item.raw.get("picture_source"))
        supplemental_source = item.raw.get("supplemental_source")
        if isinstance(supplemental_source, dict):
            source_payload["supplemental_source_name"] = _safe_text(
                supplemental_source.get("publisher") or supplemental_source.get("name")
            )
            source_payload["supplemental_source_type"] = _safe_text(supplemental_source.get("type"))
            source_payload["supplemental_source_url"] = _safe_text(supplemental_source.get("url"))
            source_payload["supplemental_source_retrieved_at"] = _safe_text(supplemental_source.get("retrieved_at"))
            source_payload["supplemental_source_evidence"] = _safe_text(supplemental_source.get("evidence"))
    resolved_topic = normalize_hot_topic(topic)
    extra_fields: dict[str, Any] = {
        "source_publisher": source_payload["source_publisher"],
        "source_retrieved_at": source.retrieved_at,
        "source_evidence": source_payload["source_evidence"],
        "source_confidence": source_confidence,
        "ai_public_metadata": {
            "country": item.country,
            "confidence": item.confidence,
            "raw": item.raw,
            "source": source_payload,
            "discovery_method": source_payload.get("discovery_method"),
            "backfill_reason": source_payload.get("backfill_reason"),
            "ranking_source_rank": source_payload.get("ranking_source_rank"),
        },
    }
    if resolved_topic is not None:
        extra_fields["topic_key"] = resolved_topic.key
        extra_fields["topic_tag"] = resolved_topic.label_cn
        extra_fields["ai_public_metadata"]["topic"] = resolved_topic.key
        extra_fields["ai_public_metadata"]["topic_label"] = resolved_topic.label_cn
    if platform == "facebook":
        extra_fields["hotspot_cn"] = {
            "title": _safe_text(item.title),
            "summary": _safe_text(item.summary),
            "hot_reason": _safe_text(source.evidence) or _safe_text(item.summary),
        }
        extra_fields["hotspot_cn_status"] = "completed"
    market_key = market.lower().strip()
    record = build_unified_record(
        rank=rank,
        market=market_key,
        source_type="ai_public",
        platform=platform,
        source_platform=platform,
        post_id=_stable_post_id(item),
        url=source_url,
        source_url=source_url,
        date_posted=item.published_at,
        source_name=source_name,
        title=item.title,
        summary=item.summary,
        source_content=source_content,
        category="ai_public_trend",
        hot_score=round(float(item.hot_score or 0), 2),
        hashtags=[platform],
        ad_material_elements=ad_elements,
        creative_reference_elements={
            "source_name": source_name,
            "source_url": source_url,
            "source_type": source_payload["source_type"],
            "source_platform": platform,
            "source_evidence": source_payload["source_evidence"],
            "source_confidence": source_payload["source_confidence"],
            "hook_angle": ad_elements["pain_point"],
            "visual_anchor": ad_elements["content_form"],
            "copy_tone": ad_elements["language_tone"],
        },
        source_metadata=source_payload,
        extra_fields=extra_fields,
    )
    annotated = annotate_record_labels(record, market)
    if resolved_topic is not None:
        annotated["topic_key"] = resolved_topic.key
        annotated["topic_tag"] = resolved_topic.label_cn
    return annotated


def normalize_ai_public_trends(
    items: Iterable[AiPublicTrendItem],
    market: str,
    limit: int,
    topic: str | None = None,
) -> list[dict[str, Any]]:
    ranked = sorted(
        items,
        key=lambda item: (
            float(item.hot_score or 0),
            float(item.confidence or 0),
            -float(item.rank or 9999),
        ),
        reverse=True,
    )
    records: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for item in ranked:
        title_key = re.sub(r"\s+", " ", item.title.lower()).strip()
        source_key = item.source.url.strip().lower()
        dedupe_key = (source_key, title_key)
        if dedupe_key in seen:
            continue
        seen.add(dedupe_key)
        records.append(trend_item_to_record(item, len(records) + 1, market, topic=topic))
        if len(records) >= max(1, limit):
            break
    return records
