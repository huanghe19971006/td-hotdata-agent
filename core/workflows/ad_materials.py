from __future__ import annotations

from typing import Any

from core.analysis.market_strategies import get_market_strategy
from core.domain.hotdata import HotdataRecord
from core.processing.record_labels import annotate_record_labels
from core.workflows.chinese_enrichment import enrich_ad_material_elements_chinese
from core.workflows.fetch_ai_public_trends import _trend_ad_elements
from core.workflows.fetch_hot_news import build_ad_material_elements
from core.workflows.fetch_social_hotdata import build_social_ad_material_elements
from core.workflows.hot_topics import normalize_hot_topic
from sources.news.models import NewsArticle


def ensure_record_ad_material_elements(record: HotdataRecord, market: str) -> HotdataRecord:
    enriched = dict(record)
    existing = enriched.get("ad_material_elements")
    if isinstance(existing, dict) and existing:
        enriched["ad_material_elements_status"] = "completed"
        return enriched

    source_type = str(enriched.get("source_type") or "").strip().lower()
    market_key = get_market_strategy(market).aliases[0]

    if source_type == "news":
        article = NewsArticle(
            category=str(enriched.get("category") or "news"),
            query=str(((enriched.get("source_metadata") or {}).get("query")) or ""),
            title=str(enriched.get("title") or enriched.get("source_content") or ""),
            url=str(enriched.get("source_url") or enriched.get("url") or ""),
            source_name=str(enriched.get("source_name") or "Google News"),
            summary=str(enriched.get("summary") or ""),
            raw=dict((enriched.get("source_metadata") or {}).get("raw") or {}),
            hot_score=float(enriched.get("hot_score") or 0.0),
        )
        ad_elements = build_ad_material_elements(article, market_key)
    elif source_type == "social":
        source_metadata = enriched.get("source_metadata") or {}
        engagement = source_metadata.get("engagement") or enriched.get("engagement") or {}
        candidate = {
            "source": str(enriched.get("source_platform") or enriched.get("platform") or "tiktok"),
            "title": str(enriched.get("title") or ""),
            "snippet": str(enriched.get("summary") or ""),
            "url": str(enriched.get("source_url") or enriched.get("url") or ""),
            "source_items": [
                {
                    "title": str(enriched.get("title") or ""),
                    "body": str(enriched.get("source_content") or enriched.get("summary") or ""),
                    "author": str(enriched.get("source_name") or ""),
                    "url": str(enriched.get("source_url") or enriched.get("url") or ""),
                    "published_at": enriched.get("date_posted"),
                    "engagement": engagement if isinstance(engagement, dict) else {},
                }
            ],
        }
        ad_elements = build_social_ad_material_elements(candidate, market_key)
    elif source_type == "ai_public":
        source_metadata = enriched.get("source_metadata") or {}
        topic_value = (
            ((enriched.get("ai_public_metadata") or {}).get("topic"))
            or enriched.get("topic_key")
            or source_metadata.get("topic")
        )
        ad_elements = _trend_ad_elements(
            str(enriched.get("source_platform") or enriched.get("platform") or "other"),
            str(enriched.get("title") or enriched.get("source_content") or ""),
            market_key,
            normalize_hot_topic(str(topic_value)) if topic_value else None,
        )
    else:
        ad_elements = {
            "market": market_key.upper(),
            "hot_keyword": str(enriched.get("title") or enriched.get("post_id") or ""),
            "context": str(enriched.get("source_content") or enriched.get("summary") or ""),
            "emotion": "Timely attention",
            "target_group": "Mobile-first consumers in the selected market",
            "demand_type": "General Cash Loan",
            "pain_point": "Short-term cash need around a current life moment",
            "hot_time_window": "Next 24-72 hours",
            "language_tone": "Local, practical, and compliant",
            "convert_incentive": "Fast application, transparent fees, flexible repayment",
            "content_form": "Social-native creative",
            "user_budget_level": "Small-Medium",
            "taboo_keyword": "100% approved, no checking, free money, guaranteed loan, hidden fee",
            "spread_motivation": "Timely local relevance",
        }

    enriched["ad_material_elements"] = ad_elements
    creative_reference = dict(enriched.get("creative_reference_elements") or {})
    creative_reference.setdefault("hook_angle", ad_elements.get("pain_point"))
    creative_reference.setdefault("visual_anchor", ad_elements.get("content_form"))
    creative_reference.setdefault("copy_tone", ad_elements.get("language_tone"))
    enriched["creative_reference_elements"] = creative_reference
    enriched["ad_material_elements_status"] = "completed"
    enriched["production_status"] = "elements_generated"
    return annotate_record_labels(enriched, market_key)


def ensure_record_ad_material_elements_chinese(record: HotdataRecord, market: str) -> tuple[HotdataRecord, list[str]]:
    enriched = ensure_record_ad_material_elements(record, market)
    translated_records, warnings = enrich_ad_material_elements_chinese([enriched], market=market)
    translated = translated_records[0] if translated_records else enriched
    translated["ad_material_elements_status"] = "completed" if translated.get("ad_material_elements") else "failed"
    translated["ad_material_elements_cn_status"] = "completed" if translated.get("ad_material_elements_cn") else "failed"
    return translated, warnings
