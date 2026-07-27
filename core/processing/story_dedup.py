from __future__ import annotations

import re
from typing import Any, Iterable


COMMON_STORY_WORDS = {
    "2026",
    "2025",
    "2024",
    "2023",
    "about",
    "after",
    "amid",
    "and",
    "are",
    "before",
    "budget",
    "daily",
    "for",
    "from",
    "how",
    "into",
    "latest",
    "money",
    "news",
    "official",
    "over",
    "philippine",
    "philippines",
    "price",
    "prices",
    "rate",
    "rates",
    "result",
    "says",
    "search",
    "signal",
    "social",
    "standings",
    "that",
    "the",
    "their",
    "this",
    "today",
    "trend",
    "trending",
    "update",
    "with",
}

STORY_ANCHORS = (
    ("earthquake", "quake", "aftershock", "tsunami", "magnitude"),
    ("storm", "typhoon", "flood", "rainfall", "weather"),
    ("nba", "finals", "knicks", "spurs", "standings", "basketball"),
    ("bts", "concert", "ticket", "tickets", "selling"),
    ("senate", "hack", "hacker", "breach", "website", "cyber"),
    ("inflation", "prices", "fuel", "fare", "meralco", "rates"),
    ("gcash", "maya", "wallet", "loan", "credit", "payday"),
)


def _text(value: Any) -> str:
    return str(value or "").strip()


def _record_text(record: dict[str, Any]) -> str:
    hotspot_cn = record.get("hotspot_cn") if isinstance(record.get("hotspot_cn"), dict) else {}
    metadata = record.get("source_metadata") if isinstance(record.get("source_metadata"), dict) else {}
    parts = [
        record.get("title"),
        record.get("summary"),
        hotspot_cn.get("title") if isinstance(hotspot_cn, dict) else "",
        hotspot_cn.get("summary") if isinstance(hotspot_cn, dict) else "",
        metadata.get("source_evidence") if isinstance(metadata, dict) else "",
    ]
    return " ".join(_text(part) for part in parts if _text(part))


def story_tokens(text: str) -> set[str]:
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    return {
        token
        for token in tokens
        if len(token) > 2 and token not in COMMON_STORY_WORDS
    }


def _anchor_tokens(tokens: set[str]) -> set[str]:
    anchors: set[str] = set()
    for group in STORY_ANCHORS:
        matched = tokens & set(group)
        if matched:
            anchors.update(group)
    return anchors


def _identity(record: dict[str, Any]) -> str:
    source_type = _text(record.get("source_type")).lower()
    category = _text(record.get("category")).lower()
    title = _text(record.get("title") or record.get("source_content")).lower()
    url = _text(record.get("source_url") or record.get("url")).lower()
    if url:
        if source_type == "ai_public" or category == "ai_public_trend":
            return f"ai-public-url-title:{url}|{title}"
        return f"url:{url}"
    post_id = _text(record.get("post_id")).lower()
    if post_id:
        return f"post:{post_id}"
    return f"title:{title}"


def _traffic_value(value: Any) -> float:
    raw = _text(value).lower().replace(",", "")
    match = re.search(r"(\d+(?:\.\d+)?)", raw)
    if not match:
        return 0.0
    number = float(match.group(1))
    if "m" in raw:
        number *= 1_000_000
    elif "k" in raw:
        number *= 1_000
    elif "万" in raw:
        number *= 10_000
    return number


def _source_metadata(record: dict[str, Any]) -> dict[str, Any]:
    metadata = record.get("source_metadata")
    return metadata if isinstance(metadata, dict) else {}


def _is_google_trend_record(record: dict[str, Any]) -> bool:
    platform = _text(record.get("source_platform") or record.get("platform")).lower()
    source_name = _text(record.get("source_name")).lower()
    return platform == "google" or "google trends" in source_name


def _is_ai_public_record(record: dict[str, Any]) -> bool:
    source_type = _text(record.get("source_type")).lower()
    category = _text(record.get("category")).lower()
    return source_type == "ai_public" or category == "ai_public_trend"


def _source_platform(record: dict[str, Any]) -> str:
    platform = _text(record.get("source_platform") or record.get("platform")).lower()
    if platform == "twitter":
        return "x"
    return platform


def _important_overlap(overlap: set[str]) -> set[str]:
    return {
        token
        for token in overlap
        if len(token) >= 5 and token not in {"daily", "money", "budget", "issue"}
    }


def _same_cross_platform_ai_public_story(left: dict[str, Any], right: dict[str, Any]) -> bool:
    left_platform = _source_platform(left)
    right_platform = _source_platform(right)
    if not left_platform or not right_platform or left_platform == right_platform:
        return False

    left_tokens = story_tokens(_record_text(left))
    right_tokens = story_tokens(_record_text(right))
    if not left_tokens or not right_tokens:
        return False

    overlap = left_tokens & right_tokens
    important_overlap = _important_overlap(overlap)
    overlap_ratio = len(overlap) / min(len(left_tokens), len(right_tokens))
    if len(overlap) >= 4 and overlap_ratio >= 0.45 and len(important_overlap) >= 2:
        return True

    shared_anchors = _anchor_tokens(left_tokens) & _anchor_tokens(right_tokens)
    return bool(shared_anchors and (overlap & shared_anchors) and len(important_overlap) >= 2)


def same_story(left: dict[str, Any], right: dict[str, Any]) -> bool:
    if _identity(left) == _identity(right):
        return True
    if _is_ai_public_record(left) and _is_ai_public_record(right):
        return _same_cross_platform_ai_public_story(left, right)

    left_tokens = story_tokens(_record_text(left))
    right_tokens = story_tokens(_record_text(right))
    if not left_tokens or not right_tokens:
        return False

    overlap = left_tokens & right_tokens
    if len(overlap) >= 3 and len(overlap) / min(len(left_tokens), len(right_tokens)) >= 0.28:
        return True

    shared_anchors = _anchor_tokens(left_tokens) & _anchor_tokens(right_tokens)
    if shared_anchors and (overlap & shared_anchors):
        return True

    return len(_important_overlap(overlap)) >= 2


def _record_score(record: dict[str, Any]) -> tuple[float, float, str]:
    if _is_google_trend_record(record):
        metadata = _source_metadata(record)
        traffic = _traffic_value(metadata.get("approx_traffic"))
        ranking_source_rank = metadata.get("ranking_source_rank")
        try:
            source_rank_score = -float(ranking_source_rank)
        except (TypeError, ValueError):
            source_rank_score = -9999.0
        return (
            traffic,
            source_rank_score,
            _text(record.get("date_posted")),
        )
    return (
        float(record.get("hot_score") or 0.0),
        0.0,
        _text(record.get("date_posted")),
    )


def _related_record_summary(record: dict[str, Any]) -> dict[str, Any]:
    return {
        "post_id": record.get("post_id"),
        "platform": record.get("platform"),
        "source_platform": record.get("source_platform"),
        "source_name": record.get("source_name"),
        "title": record.get("title"),
        "url": record.get("source_url") or record.get("url"),
        "hot_score": record.get("hot_score"),
    }


def deduplicate_story_records(records: Iterable[dict[str, Any]], limit: int | None = None) -> list[dict[str, Any]]:
    clusters: list[list[dict[str, Any]]] = []
    for record in records:
        if not isinstance(record, dict):
            continue
        matched_cluster: list[dict[str, Any]] | None = None
        for cluster in clusters:
            if any(same_story(existing, record) for existing in cluster):
                matched_cluster = cluster
                break
        if matched_cluster is None:
            clusters.append([record])
        else:
            matched_cluster.append(record)

    representatives: list[dict[str, Any]] = []
    for cluster in clusters:
        representative = max(cluster, key=_record_score)
        merged = dict(representative)
        related = [
            _related_record_summary(item)
            for item in cluster
            if _identity(item) != _identity(representative)
        ]
        if related:
            existing_related = merged.get("related_records") if isinstance(merged.get("related_records"), list) else []
            merged["event_cluster_size"] = max(int(merged.get("event_cluster_size") or 1), len(cluster))
            merged["related_records"] = [*existing_related, *related]
        representatives.append(merged)

    representatives.sort(key=_record_score, reverse=True)
    results: list[dict[str, Any]] = []
    for index, record in enumerate(representatives[:limit] if limit else representatives, start=1):
        merged = dict(record)
        merged["rank"] = index
        results.append(merged)
    return results
