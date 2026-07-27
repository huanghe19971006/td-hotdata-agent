from __future__ import annotations

import hashlib
import json
import logging
import math
import re
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from config.market_profiles import get_market_profile
from config.settings import HotSocialConfig, LoggingConfig
from core.analysis.market_strategies import get_market_strategy
from core.analysis.schema import normalize_ad_elements
from core.logging_setup import emit_readable_log
from core.processing.record_labels import annotate_record_labels
from core.processing.story_dedup import deduplicate_story_records
from core.processing.unified_record import build_unified_record
from core.workflows.google_trends_categories import (
    GOOGLE_TRENDS_CATEGORIES,
    GoogleTrendsCategory,
    google_trends_category_from_topic,
)
logger = logging.getLogger(__name__)

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
SAVED_JSON_RE = re.compile(r"\[last30days\] Saved output to (?P<path>.+?\.json)")
LOG_TAIL_CHARS = 3000

SOCIAL_SOURCE_WEIGHTS: dict[str, float] = {
    "x": 28.0,
    "tiktok": 26.0,
    "instagram": 23.0,
    "youtube": 22.0,
    "reddit": 20.0,
    "threads": 18.0,
    "hackernews": 8.0,
    "polymarket": 8.0,
}

SOCIAL_ENGAGEMENT_FIELDS = (
    "likes",
    "like_count",
    "views",
    "view_count",
    "comments",
    "comment_count",
    "num_comments",
    "shares",
    "reposts",
    "retweets",
    "score",
    "upvotes",
)

HEAT_SCORE_METRIC_KEYS = (
    "views",
    "likes",
    "comments",
    "shares",
    "reposts",
    "upvotes",
    "discussion_count",
    "discussion_signal",
    "views_per_hour",
    "discussion_per_hour",
    "velocity_signal",
)

SOCIAL_PROFILES: tuple[dict[str, object], ...] = tuple(
    get_market_profile("ph")["social"]["profiles"]
)

DEFAULT_SOCIAL_PROFILE: dict[str, str] = dict(
    get_market_profile("ph")["social"]["default_profile"]
)

LAST30DAYS_SCRIPT_CANDIDATES = (
    Path.home() / ".agents" / "skills" / "last30days" / "scripts" / "last30days.py",
    Path.home() / ".codex" / "skills" / "last30days" / "scripts" / "last30days.py",
)

SOCIAL_REFILL_LOOKBACK_DAYS = (7, 14, 30)
SOCIAL_REFILL_LIMIT_MULTIPLIERS = (5, 10, 20, 30)
SOCIAL_ALLOWED_SOURCES = ("tiktok",)

SOCIAL_EVENT_STOP_WORDS = {
    "about",
    "after",
    "amid",
    "and",
    "are",
    "before",
    "budget",
    "budgets",
    "consumer",
    "cost",
    "costs",
    "daily",
    "discuss",
    "discussing",
    "discussion",
    "from",
    "has",
    "have",
    "into",
    "its",
    "life",
    "may",
    "moment",
    "more",
    "new",
    "not",
    "now",
    "over",
    "people",
    "philippine",
    "philippines",
    "post",
    "public",
    "says",
    "social",
    "that",
    "the",
    "their",
    "this",
    "trend",
    "trending",
    "user",
    "users",
    "viral",
    "was",
    "were",
    "what",
    "when",
    "with",
}

SOCIAL_EVENT_ANCHORS: tuple[tuple[str, ...], ...] = (
    ("earthquake", "quake", "aftershock", "magnitude", "tsunami"),
    ("drown", "drowned", "drowning", "swim", "swimmer", "student", "university"),
    ("typhoon", "storm", "flood", "landslide", "evacuation"),
    ("fire", "explosion", "crash", "accident", "dead", "killed", "missing"),
    ("election", "mayor", "senator", "president", "government"),
)


def _split_csv(value: str | Iterable[str] | None) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str):
        raw_items = value.split(",")
    else:
        raw_items = value
    return tuple(item.strip().lower() for item in raw_items if item and item.strip())


def normalize_social_sources(sources: str | Iterable[str] | None = None) -> tuple[str, ...]:
    requested = _split_csv(sources) or HotSocialConfig.DEFAULT_SOURCES
    normalized = tuple(source for source in requested if source in SOCIAL_ALLOWED_SOURCES)
    return tuple(dict.fromkeys(normalized)) or SOCIAL_ALLOWED_SOURCES


def _strip_ansi(value: str) -> str:
    return ANSI_RE.sub("", value or "")


def _load_json_from_stdout(stdout: str) -> dict[str, Any]:
    cleaned = _strip_ansi(stdout)
    saved_match = SAVED_JSON_RE.search(cleaned)
    if saved_match:
        path = Path(saved_match.group("path")).expanduser()
        if path.exists():
            with path.open("r", encoding="utf-8") as f:
                return json.load(f)

    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("last30days did not return JSON output.")
    return json.loads(cleaned[start : end + 1])


def _tail_text(value: str, limit: int = LOG_TAIL_CHARS) -> str:
    cleaned = _strip_ansi(value or "").strip()
    if len(cleaned) <= limit:
        return cleaned
    return f"...{cleaned[-limit:]}"


def _safe_command_for_log(command: list[str]) -> str:
    # The command itself does not contain secret values; keep it compact for API diagnostics.
    return " ".join(command)


def _pretty_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2)


def _resolve_last30days_script_path() -> Path:
    configured = str(HotSocialConfig.LAST30DAYS_SCRIPT_PATH or "").strip()
    if configured:
        configured_path = Path(configured).expanduser()
        if configured_path.exists():
            return configured_path
        raise FileNotFoundError(
            f"last30days script not found: {configured_path}. "
            "Set HOT_SOCIAL_LAST30DAYS_SCRIPT_PATH to a valid script path."
        )

    for candidate in LAST30DAYS_SCRIPT_CANDIDATES:
        if candidate.exists():
            return candidate

    searched = ", ".join(str(path) for path in LAST30DAYS_SCRIPT_CANDIDATES)
    raise FileNotFoundError(
        "last30days script not found. "
        "Set HOT_SOCIAL_LAST30DAYS_SCRIPT_PATH. "
        f"Searched: {searched}"
    )


def run_last30days_social_report(
    market: str,
    lookback_days: int,
    sources: Iterable[str],
    limit: int,
    topic: str | None = None,
) -> dict[str, Any]:
    script_path = _resolve_last30days_script_path()

    save_dir = Path(HotSocialConfig.LAST30DAYS_SAVE_DIR)
    save_dir.mkdir(parents=True, exist_ok=True)

    source_list = list(sources)
    resolved_category = google_trends_category_from_topic(topic)
    query_topic = _social_query_topic(market, resolved_category)
    query_plan = _build_social_query_plan(market, source_list, limit, resolved_category)
    plan_file = tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False)
    try:
        json.dump(query_plan, plan_file, ensure_ascii=False)
        plan_file.close()

        command = [
            HotSocialConfig.LAST30DAYS_PYTHON,
            str(script_path),
            query_topic,
            "--days",
            str(max(1, lookback_days)),
            "--emit=json",
            "--save-dir",
            str(save_dir),
            "--save-suffix",
            "social",
            "--search",
            ",".join(source_list),
            "--plan",
            plan_file.name,
        ]
        if HotSocialConfig.QUICK_MODE:
            command.append("--quick")

        emit_readable_log(
            "LAST30DAYS REQUEST",
            [
                ("topic", query_topic),
                ("sources", ",".join(source_list)),
                ("command", _safe_command_for_log(command)),
                ("plan", _pretty_json(query_plan)),
            ],
            enabled=LoggingConfig.LAST30DAYS_IO_ENABLED,
        )
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=HotSocialConfig.RUN_TIMEOUT_SECONDS,
            check=False,
        )
    finally:
        Path(plan_file.name).unlink(missing_ok=True)

    if completed.returncode != 0:
        stdout_tail = _tail_text(completed.stdout)
        stderr_tail = _tail_text(completed.stderr)
        emit_readable_log(
            "LAST30DAYS RESPONSE",
            [
                ("returncode", str(completed.returncode)),
                ("stdout", stdout_tail or "<empty>"),
                ("stderr", stderr_tail or "<empty>"),
            ],
            enabled=LoggingConfig.LAST30DAYS_IO_ENABLED,
        )
        raise RuntimeError(
            "last30days social report failed. "
            f"returncode={completed.returncode}; "
            f"sources={','.join(source_list)}; "
            f"command={_safe_command_for_log(command)}; "
            f"stderr_tail={stderr_tail or '<empty>'}; "
            f"stdout_tail={stdout_tail or '<empty>'}"
        )
    report = _load_json_from_stdout(completed.stdout)
    emit_readable_log(
        "LAST30DAYS RESPONSE",
        [
            ("returncode", str(completed.returncode)),
            ("stdout", _tail_text(completed.stdout) or "<empty>"),
            ("parsed_report", _pretty_json(report)),
        ],
        enabled=LoggingConfig.LAST30DAYS_IO_ENABLED,
    )
    return report


def _country_name(market_profile: dict[str, Any]) -> str:
    return str(market_profile.get("country_name_en") or market_profile.get("country_code") or "").strip()


def _resolve_social_category(topic: GoogleTrendsCategory | str | None) -> GoogleTrendsCategory | None:
    if isinstance(topic, GoogleTrendsCategory):
        return topic
    return google_trends_category_from_topic(topic)


def _social_query_topic(market: str, category: GoogleTrendsCategory | None) -> str:
    market_profile = get_market_profile(market)
    if category is None:
        return str(market_profile["social"]["default_topic"])
    country_name = _country_name(market_profile)
    return f"{country_name} recent trending {category.lens_en}"


def _build_category_subqueries(
    market: str,
    category: GoogleTrendsCategory,
    source_list: list[str],
) -> list[dict[str, Any]]:
    market_profile = get_market_profile(market)
    country_name = _country_name(market_profile)
    country_code = str(market_profile.get("country_code") or "").strip()
    location = " ".join(part for part in (country_name, country_code) if part)
    return [
        {
            "label": f"category_{category.id}_trending",
            "search_query": f"{location} {category.search_terms_en}",
            "ranking_query": f"In {country_name}, {category.social_ranking_question}",
            "weight": 1.25,
            "sources": source_list,
        },
        {
            "label": f"category_{category.id}_viral_discussion",
            "search_query": f"{location} viral trending discussion {category.search_terms_en}",
            "ranking_query": f"What {category.label_cn} related topics in {country_name} show the strongest social engagement, comments, shares, views, or reposts right now?",
            "weight": 1.05,
            "sources": source_list,
        },
        {
            "label": f"category_{category.id}_consumer_reaction",
            "search_query": f"{location} {category.search_terms_en} consumer reaction budget shopping daily life",
            "ranking_query": f"Which {category.label_cn} trends in {country_name} are most usable for compliant consumer-finance advertising inspiration?",
            "weight": 0.9,
            "sources": source_list,
        },
    ]


def _build_all_category_subqueries(market: str, source_list: list[str]) -> list[dict[str, Any]]:
    market_profile = get_market_profile(market)
    country_name = _country_name(market_profile)
    country_code = str(market_profile.get("country_code") or "").strip()
    location = " ".join(part for part in (country_name, country_code) if part)
    return [
        {
            "label": f"category_{category.id}_trending",
            "search_query": f"{location} {category.search_terms_en}",
            "ranking_query": f"In {country_name}, {category.social_ranking_question}",
            "weight": 1.0,
            "sources": source_list,
        }
        for category in GOOGLE_TRENDS_CATEGORIES
    ]


def _build_social_query_plan(
    market: str,
    sources: list[str],
    limit: int,
    topic: GoogleTrendsCategory | str | None = None,
) -> dict[str, Any]:
    source_list = sources or list(HotSocialConfig.DEFAULT_SOURCES)
    resolved_category = _resolve_social_category(topic)
    raw_topic = _social_query_topic(market, resolved_category)
    subqueries = (
        _build_category_subqueries(market, resolved_category, source_list)
        if resolved_category is not None
        else _build_all_category_subqueries(market, source_list)
    )
    notes = [
        f"td-hotdata-agent social plan for {raw_topic}",
        f"Return the hottest {max(1, limit)} ranked candidates available for the requested sources.",
        "Preserve engagement metrics used for heat evaluation, including views, likes, comments, shares, reposts, and upvotes/score when available.",
    ]
    if resolved_category is not None:
        notes.append(
            f"Category filter is {resolved_category.label_cn} (google_category:{resolved_category.id}); exclude unrelated general trends unless they directly connect to this domain."
        )
    return {
        "intent": "breaking_news",
        "freshness_mode": "strict_recent",
        "cluster_mode": "story",
        "raw_topic": raw_topic,
        "topic": f"google_category:{resolved_category.id}" if resolved_category else None,
        "topic_label": resolved_category.label_cn if resolved_category else None,
        "source_weights": {
            source: SOCIAL_SOURCE_WEIGHTS.get(source, 1.0)
            for source in source_list
        },
        "subqueries": subqueries,
        "notes": notes,
    }


def _candidate_text(candidate: dict[str, Any]) -> str:
    parts = [
        str(candidate.get("title") or ""),
        str(candidate.get("snippet") or ""),
    ]
    for source_item in candidate.get("source_items") or []:
        if isinstance(source_item, dict):
            parts.append(str(source_item.get("body") or ""))
    return " ".join(part.strip() for part in parts if part and part.strip())


def _event_tokens(text: str) -> set[str]:
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    return {
        token
        for token in tokens
        if len(token) > 2 and token not in SOCIAL_EVENT_STOP_WORDS
    }


def _event_anchor_tokens(tokens: set[str]) -> set[str]:
    anchors: set[str] = set()
    for group in SOCIAL_EVENT_ANCHORS:
        matched = tokens & set(group)
        if matched:
            anchors.update(group)
    return anchors


def _same_social_event(left: dict[str, Any], right: dict[str, Any]) -> bool:
    left_tokens = _event_tokens(_candidate_text(left))
    right_tokens = _event_tokens(_candidate_text(right))
    if not left_tokens or not right_tokens:
        return False

    overlap = left_tokens & right_tokens
    if len(overlap) >= 3 and len(overlap) / min(len(left_tokens), len(right_tokens)) >= 0.28:
        return True

    left_anchors = _event_anchor_tokens(left_tokens)
    right_anchors = _event_anchor_tokens(right_tokens)
    shared_anchors = left_anchors & right_anchors
    if shared_anchors and (overlap & shared_anchors):
        return True

    important_overlap = {
        token
        for token in overlap
        if len(token) >= 5 and token not in {"daily", "money", "budget", "issue"}
    }
    return len(important_overlap) >= 2


def _related_candidate_summary(candidate: dict[str, Any]) -> dict[str, Any]:
    source_items = [item for item in candidate.get("source_items") or [] if isinstance(item, dict)]
    primary_item = source_items[0] if source_items else {}
    return {
        "candidate_id": candidate.get("candidate_id"),
        "item_id": candidate.get("item_id"),
        "source": candidate.get("source") or primary_item.get("source"),
        "title": candidate.get("title") or primary_item.get("title"),
        "url": candidate.get("url") or primary_item.get("url"),
        "source_name": primary_item.get("author") or primary_item.get("container"),
        "hot_score": compute_social_hot_score(candidate),
        "final_score": candidate.get("final_score"),
    }


def cluster_social_event_candidates(candidates: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    clusters: list[list[dict[str, Any]]] = []
    for candidate in candidates:
        matched_cluster: list[dict[str, Any]] | None = None
        for cluster in clusters:
            if any(_same_social_event(existing, candidate) for existing in cluster):
                matched_cluster = cluster
                break
        if matched_cluster is None:
            clusters.append([candidate])
        else:
            matched_cluster.append(candidate)

    clustered: list[dict[str, Any]] = []
    for cluster in clusters:
        representative = max(
            cluster,
            key=lambda item: (
                compute_social_hot_score(item),
                float(item.get("final_score") or 0.0),
            ),
        )
        merged = dict(representative)
        related = [
            _related_candidate_summary(item)
            for item in cluster
            if _candidate_identity(item) != _candidate_identity(representative)
        ]
        if related:
            merged["_event_cluster_size"] = len(cluster)
            merged["_related_candidates"] = related
            merged["_event_evidence_sources"] = sorted(
                {
                    str(summary.get("source") or "").strip()
                    for summary in [_related_candidate_summary(representative), *related]
                    if str(summary.get("source") or "").strip()
                }
            )
        clustered.append(merged)

    clustered.sort(
        key=lambda item: (
            compute_social_hot_score(item),
            float(item.get("final_score") or 0.0),
        ),
        reverse=True,
    )
    return clustered


def _profile_for_text(text: str, market: str) -> dict[str, str]:
    social_config = get_market_profile(market)["social"]
    social_profiles = social_config["profiles"]
    default_social_profile = social_config["default_profile"]
    normalized = text.lower()
    priority_keywords = {"Pamasahe / Fuel Cost", "Tuition / School Allowance"}
    for profile in social_profiles:
        if profile.get("hot_keyword") not in priority_keywords:
            continue
        terms = profile["terms"]
        if isinstance(terms, tuple) and any(term in normalized for term in terms):
            return {key: str(value) for key, value in profile.items() if key != "terms"}

    for profile in social_profiles:
        if profile.get("hot_keyword") in priority_keywords:
            continue
        terms = profile["terms"]
        if isinstance(terms, tuple) and any(term in normalized for term in terms):
            return {key: str(value) for key, value in profile.items() if key != "terms"}
    return dict(default_social_profile)


def _engagement_total(candidate: dict[str, Any]) -> float:
    total = 0.0
    engagement = candidate.get("engagement")
    if isinstance(engagement, (int, float)):
        total += float(engagement)
    for source_item in candidate.get("source_items") or []:
        if not isinstance(source_item, dict):
            continue
        item_engagement = source_item.get("engagement") or {}
        if not isinstance(item_engagement, dict):
            continue
        for field in SOCIAL_ENGAGEMENT_FIELDS:
            value = item_engagement.get(field)
            if isinstance(value, (int, float)):
                total += float(value)
    return total


def _numeric_value(payload: dict[str, Any], *keys: str) -> float:
    for key in keys:
        value = payload.get(key)
        if isinstance(value, (int, float)):
            return float(value)
    return 0.0


def _parse_published_at(raw: Any) -> datetime | None:
    value = str(raw or "").strip()
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _social_heat_breakdown(candidate: dict[str, Any]) -> dict[str, float]:
    source_items = [item for item in candidate.get("source_items") or [] if isinstance(item, dict)]
    primary_item = source_items[0] if source_items else {}
    engagement = primary_item.get("engagement") or {}
    if not isinstance(engagement, dict):
        engagement = {}

    views = _numeric_value(engagement, "views", "view_count", "impressions", "play_count")
    likes = _numeric_value(engagement, "likes", "like_count")
    comments = _numeric_value(engagement, "comments", "comment_count", "num_comments", "replies")
    shares = _numeric_value(engagement, "shares")
    reposts = _numeric_value(engagement, "reposts", "retweets")
    upvotes = _numeric_value(engagement, "upvotes", "score")

    discussion_count = comments + shares + reposts + upvotes
    discussion_signal = comments * 4.0 + shares * 3.0 + reposts * 3.0 + upvotes * 1.5 + likes * 0.5

    published_at = _parse_published_at(primary_item.get("published_at"))
    age_hours = 24.0
    if published_at is not None:
        age_hours = max((datetime.now(timezone.utc) - published_at).total_seconds() / 3600.0, 1.0)

    views_per_hour = views / age_hours if views > 0 else 0.0
    discussion_per_hour = discussion_signal / age_hours if discussion_signal > 0 else 0.0
    velocity_signal = views_per_hour + discussion_per_hour * 20.0

    final_score = float(candidate.get("final_score") or 0.0)
    view_score = min(math.log10(views + 1.0) * 10.0, 30.0)
    discussion_score = min(math.log10(discussion_signal + 1.0) * 12.0, 30.0)
    velocity_score = min(math.log10(velocity_signal + 1.0) * 8.0, 25.0)
    final_score_assist = min(max(final_score, 0.0), 100.0) * 0.15
    hot_score = round(view_score + discussion_score + velocity_score + final_score_assist, 2)

    return {
        "views": round(views, 2),
        "likes": round(likes, 2),
        "comments": round(comments, 2),
        "shares": round(shares, 2),
        "reposts": round(reposts, 2),
        "upvotes": round(upvotes, 2),
        "discussion_count": round(discussion_count, 2),
        "discussion_signal": round(discussion_signal, 2),
        "age_hours": round(age_hours, 2),
        "views_per_hour": round(views_per_hour, 2),
        "discussion_per_hour": round(discussion_per_hour, 2),
        "velocity_signal": round(velocity_signal, 2),
        "view_score": round(view_score, 2),
        "discussion_score": round(discussion_score, 2),
        "velocity_score": round(velocity_score, 2),
        "final_score": round(final_score, 2),
        "final_score_assist": round(final_score_assist, 2),
        "hot_score": hot_score,
    }


def compute_social_hot_score(candidate: dict[str, Any]) -> float:
    return _social_heat_breakdown(candidate)["hot_score"]


def _heat_score_coefficients(
    social_heat: dict[str, float],
    engagement: dict[str, Any],
) -> dict[str, float]:
    coefficients: dict[str, float] = {}
    for key in HEAT_SCORE_METRIC_KEYS:
        value = social_heat.get(key)
        if isinstance(value, (int, float)):
            coefficients[key] = round(float(value), 2)

    for field in ("views", "view_count", "impressions", "play_count"):
        if field in engagement and "views" not in coefficients:
            try:
                coefficients["views"] = round(float(engagement[field]), 2)
                break
            except (TypeError, ValueError):
                continue
    for field, target in (
        ("likes", "likes"),
        ("like_count", "likes"),
        ("comments", "comments"),
        ("comment_count", "comments"),
        ("num_comments", "comments"),
        ("replies", "comments"),
        ("shares", "shares"),
        ("reposts", "reposts"),
        ("retweets", "reposts"),
        ("upvotes", "upvotes"),
        ("score", "upvotes"),
    ):
        if target in coefficients or field not in engagement:
            continue
        try:
            coefficients[target] = round(float(engagement[field]), 2)
        except (TypeError, ValueError):
            continue

    return coefficients


def build_social_ad_material_elements(candidate: dict[str, Any], market: str = "ph") -> dict[str, Any]:
    market_profile = get_market_profile(market)
    text = _candidate_text(candidate)
    profile = _profile_for_text(text, market)
    source = str(candidate.get("source") or "social")
    title = str(candidate.get("title") or "social post")
    elements = {
        "market": market_profile["country_code"],
        "hot_keyword": profile["hot_keyword"],
        "context": f"{profile['context']} - social reference: {title} ({source})",
        "emotion": profile["emotion"],
        "target_group": profile["target_group"],
        "demand_type": profile["demand_type"],
        "pain_point": profile["pain_point"],
        "hot_time_window": profile["hot_time_window"],
        "language_tone": profile["language_tone"],
        "convert_incentive": profile["convert_incentive"],
        "content_form": profile["content_form"],
        "user_budget_level": profile["user_budget_level"],
        "taboo_keyword": "100% approved, no checking, free money, guaranteed loan, hidden fee",
        "spread_motivation": profile["spread_motivation"],
    }
    return normalize_ad_elements(elements, market_profile["country_code"])


def _stable_post_id(candidate: dict[str, Any]) -> str:
    raw = "|".join(
        str(candidate.get(key) or "")
        for key in ("candidate_id", "item_id", "source", "url", "title")
    )
    digest = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]
    return f"social-{digest}"


def candidate_to_record(
    candidate: dict[str, Any],
    rank: int,
    market: str,
    topic: str | None = None,
) -> dict[str, Any]:
    source_items = [item for item in candidate.get("source_items") or [] if isinstance(item, dict)]
    primary_item = source_items[0] if source_items else {}
    social_heat = _social_heat_breakdown(candidate)
    primary_engagement = primary_item.get("engagement") or {}
    if not isinstance(primary_engagement, dict):
        primary_engagement = {}
    heat_score_coefficients = _heat_score_coefficients(social_heat, primary_engagement)
    ad_elements = build_social_ad_material_elements(candidate, market)
    market_key = get_market_strategy(market).aliases[0]
    original_source_platform = str(candidate.get("source") or primary_item.get("source") or "social")
    source_platform = "tiktok"
    title = str(candidate.get("title") or primary_item.get("title") or "")
    summary = str(candidate.get("snippet") or primary_item.get("body") or "")
    content = _candidate_text(candidate)
    source_name = primary_item.get("author") or primary_item.get("container") or source_platform
    resolved_category = google_trends_category_from_topic(topic)
    related_candidates = [
        item for item in candidate.get("_related_candidates") or [] if isinstance(item, dict)
    ]
    event_cluster_size = int(candidate.get("_event_cluster_size") or (len(related_candidates) + 1))
    event_evidence_sources = candidate.get("_event_evidence_sources") or [source_platform]
    extra_fields: dict[str, Any] = {
        "engagement": primary_engagement,
        "social_heat": social_heat,
        "heat_score_coefficients": heat_score_coefficients,
        "event_cluster_size": event_cluster_size,
        "related_records": related_candidates,
        "social_metadata": {
            "candidate_id": candidate.get("candidate_id"),
            "item_id": candidate.get("item_id"),
            "sources": event_evidence_sources,
            "explanation": candidate.get("explanation"),
            "source_items": source_items,
            "event_cluster_size": event_cluster_size,
            "related_records": related_candidates,
            "original_source_platform": original_source_platform,
        },
        "ranking_signals": {
            "freshness": candidate.get("freshness"),
            "local_relevance": candidate.get("local_relevance"),
            "source_quality": candidate.get("source_quality"),
            "rrf_score": candidate.get("rrf_score"),
            "rerank_score": candidate.get("rerank_score"),
            "final_score": candidate.get("final_score"),
        },
    }
    if resolved_category is not None:
        extra_fields["topic_key"] = f"google_category:{resolved_category.id}"
        extra_fields["topic_tag"] = resolved_category.label_cn
        extra_fields["google_trends_category_id"] = resolved_category.id
        extra_fields["google_trends_category_label"] = resolved_category.label_cn

    record = build_unified_record(
        rank=rank,
        market=market_key,
        source_type="social",
        platform="social",
        source_platform=source_platform,
        post_id=_stable_post_id(candidate),
        url=str(candidate.get("url") or primary_item.get("url") or ""),
        source_url=str(candidate.get("url") or primary_item.get("url") or ""),
        date_posted=primary_item.get("published_at"),
        source_name=str(source_name),
        title=title,
        summary=summary,
        source_content=content,
        category="social",
        hot_score=social_heat["hot_score"],
        hashtags=[source_platform],
        ad_material_elements=ad_elements,
        creative_reference_elements={
            "source_platform": source_platform,
            "source_name": source_name,
            "hook_angle": ad_elements["pain_point"],
            "visual_anchor": ad_elements["content_form"],
            "copy_tone": ad_elements["language_tone"],
        },
        source_metadata={
            "candidate_id": candidate.get("candidate_id"),
            "item_id": candidate.get("item_id"),
            "sources": event_evidence_sources,
            "explanation": candidate.get("explanation"),
            "source_items": source_items,
            "event_cluster_size": event_cluster_size,
            "related_records": related_candidates,
            "original_source_platform": original_source_platform,
            "engagement": primary_engagement,
            "social_heat": social_heat,
            "heat_score_coefficients": heat_score_coefficients,
            "ranking_signals": {
                "freshness": candidate.get("freshness"),
                "local_relevance": candidate.get("local_relevance"),
                "source_quality": candidate.get("source_quality"),
                "rrf_score": candidate.get("rrf_score"),
                "rerank_score": candidate.get("rerank_score"),
                "final_score": candidate.get("final_score"),
            },
        },
        extra_fields=extra_fields,
    )
    annotated = annotate_record_labels(record, market)
    if resolved_category is not None:
        annotated["topic_key"] = f"google_category:{resolved_category.id}"
        annotated["topic_tag"] = resolved_category.label_cn
        annotated["google_trends_category_id"] = resolved_category.id
        annotated["google_trends_category_label"] = resolved_category.label_cn
    return annotated


def records_from_last30days_report(
    report: dict[str, Any],
    limit: int,
    market: str = "ph",
    topic: str | None = None,
) -> list[dict[str, Any]]:
    candidates = [item for item in report.get("ranked_candidates") or [] if isinstance(item, dict)]
    resolved_category = google_trends_category_from_topic(topic)
    if resolved_category is not None:
        candidates = [
            candidate for candidate in candidates
            if _candidate_matches_category(candidate, resolved_category)
        ]
    candidates.sort(
        key=lambda item: (
            compute_social_hot_score(item),
            float(item.get("final_score") or 0.0),
        ),
        reverse=True,
    )
    candidates = cluster_social_event_candidates(candidates)
    return [
        candidate_to_record(candidate, index, market, topic=topic)
        for index, candidate in enumerate(candidates[: max(1, limit)], start=1)
    ]


def _candidate_matches_category(candidate: dict[str, Any], category: GoogleTrendsCategory) -> bool:
    terms = {
        token.lower()
        for token in re.findall(r"[a-z0-9]+", f"{category.search_terms_en} {category.lens_en}")
        if len(token) >= 3 and token.lower() not in SOCIAL_EVENT_STOP_WORDS
    }
    if not terms:
        return True
    text = _candidate_text(candidate).lower()
    tokens = set(re.findall(r"[a-z0-9]+", text))
    return bool(terms & tokens) or any(term in text for term in terms if " " in term)


def _candidate_identity(candidate: dict[str, Any]) -> str:
    url = str(candidate.get("url") or "").strip().lower()
    if url:
        return f"url:{url}"

    raw = "|".join(
        str(candidate.get(key) or "").strip().lower()
        for key in ("candidate_id", "item_id", "source", "title")
    )
    return f"raw:{hashlib.sha1(raw.encode('utf-8')).hexdigest()}"


def _merge_ranked_candidate_reports(reports: Iterable[dict[str, Any]]) -> dict[str, Any]:
    merged: dict[str, Any] = {"ranked_candidates": []}
    seen: set[str] = set()
    for report in reports:
        for candidate in report.get("ranked_candidates") or []:
            if not isinstance(candidate, dict):
                continue
            identity = _candidate_identity(candidate)
            if identity in seen:
                continue
            seen.add(identity)
            merged["ranked_candidates"].append(candidate)
    return merged


def _expanded_sources(sources: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(source for source in sources if source in SOCIAL_ALLOWED_SOURCES) or SOCIAL_ALLOWED_SOURCES


def _initial_social_candidate_limit(top_n: int, topic: str | None) -> int:
    return max(1, top_n * 3 if google_trends_category_from_topic(topic) is not None else top_n)


def default_output_path(market: str, days: int, limit: int) -> Path:
    market_key = get_market_strategy(market).aliases[0]
    return Path(HotSocialConfig.OUTPUT_DIR) / f"{market_key}-hot-social-last{days}d-top{limit}.json"


def fetch_social_hotdata_records(
    market: str = "ph",
    sources: str | Iterable[str] | None = None,
    lookback_days: int | None = None,
    limit: int | None = None,
    report: dict[str, Any] | None = None,
    topic: str | None = None,
) -> list[dict[str, Any]]:
    strategy = get_market_strategy(market)
    market_key = strategy.aliases[0]

    days = max(1, lookback_days or HotSocialConfig.DEFAULT_LOOKBACK_DAYS)
    top_n = max(1, limit or HotSocialConfig.DEFAULT_LIMIT)
    candidate_limit = _initial_social_candidate_limit(top_n, topic)
    normalized_sources = normalize_social_sources(sources)
    if report:
        records = records_from_last30days_report(report, candidate_limit, market_key, topic=topic)
        return deduplicate_story_records(records, limit=top_n)
    else:
        reports = [
            run_last30days_social_report(market_key, days, normalized_sources, candidate_limit, topic=topic)
        ]
        merged_report = _merge_ranked_candidate_reports(reports)
        records = records_from_last30days_report(merged_report, candidate_limit, market_key, topic=topic)
        deduped = deduplicate_story_records(records, limit=top_n)
        if len(deduped) >= top_n:
            return deduped

        for index, refill_days in enumerate(SOCIAL_REFILL_LOOKBACK_DAYS):
            multiplier = SOCIAL_REFILL_LIMIT_MULTIPLIERS[min(index, len(SOCIAL_REFILL_LIMIT_MULTIPLIERS) - 1)]
            refill_limit = max(candidate_limit + 1, top_n * multiplier)
            reports.append(
                run_last30days_social_report(
                    market_key,
                    max(days, refill_days),
                    _expanded_sources(normalized_sources),
                    refill_limit,
                    topic=topic,
                )
            )
            merged_report = _merge_ranked_candidate_reports(reports)
            records = records_from_last30days_report(merged_report, max(candidate_limit, refill_limit), market_key, topic=topic)
            deduped = deduplicate_story_records(records, limit=top_n)
            if len(deduped) >= top_n:
                break
        return deduped
