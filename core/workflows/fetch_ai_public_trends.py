from __future__ import annotations

import json
import logging
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable
from html import unescape
from urllib.parse import quote_plus, unquote_plus, urlparse

import requests

from core.browser.playwright_client import run_with_playwright_page
from config.market_profiles import MARKET_PROFILES, get_market_profile
from config.settings import AiPublicTrendsConfig
from core.analysis.market_strategies import get_market_strategy
from core.gemini_client import GeminiClient
from core.processing.story_dedup import deduplicate_story_records
from core.trends import AiPublicTrendItem, normalize_ai_public_trends
from core.workflows.google_trends_categories import (
    google_trends_category_id_from_topic,
    google_trends_category_label,
)
from core.workflows.hot_topics import HotTopic, normalize_hot_topic
from sources.news.google_trends import (
    GoogleTrendItem,
    GoogleTrendsUiClient,
    google_trends_days_warning,
    google_trends_hours_for_days,
)

logger = logging.getLogger(__name__)

PUBLIC_TRENDS_REFILL_MULTIPLIERS = (5, 10, 20, 30)

COUNTRY_BY_MARKET = {
    key: (value["country_code"], value["country_name_en"])
    for key, value in MARKET_PROFILES.items()
}

SUPPORTED_PLATFORMS = {"google", "x", "facebook", "news", "other"}
ALLOWED_SOURCE_HOSTS: dict[str, tuple[str, ...]] = {
    "google": ("trends.google.com",),
    "x": ("x.com", "twitter.com", "twitter-trending.com", "trends24.in", "getdaytrends.com"),
    "facebook": ("facebook.com", "www.facebook.com"),
}
PLATFORM_SOURCE_LABELS: dict[str, str] = {
    "google": "Google Trends on trends.google.com",
    "x": "X/Twitter trend rankings on x.com, twitter-trending.com, Trends24, or GetDayTrends",
    "facebook": "Facebook on facebook.com",
}
PLATFORM_QUERY_HINTS: dict[str, str] = {
    "google": "Prefer Trending Now, daily search trends, and region-specific Google Trends pages.",
    "x": "Prefer public Philippines X/Twitter trending pages that list multiple current trends or hashtags, such as twitter-trending.com, Trends24, or GetDayTrends.",
    "facebook": "Prefer public web pages that explicitly describe what is viral, heavily shared, or hottest on Facebook in the target country, including public pages, creators, posts, fandoms, incidents, and discussions.",
}

GOOGLE_TRENDS_TOPIC_TERMS: dict[str, tuple[str, ...]] = {
    "entertainment": ("celebrity", "movie", "music", "concert", "showbiz", "actor", "actress", "artist", "singer", "tv", "drama"),
    "sports": ("sport", "basketball", "football", "fifa", "nba", "pba", "uaap", "volleyball", "boxing", "match", "game"),
    "social_news": ("earthquake", "typhoon", "flood", "crime", "accident", "arrest", "missing", "death", "public", "community"),
    "holiday": ("holiday", "festival", "fiesta", "christmas", "new year", "eid", "ramadan", "travel", "celebration"),
    "policy": ("government", "policy", "senate", "law", "regulation", "election", "deped", "doh", "bsp", "mayor"),
    "consumption": ("price", "sale", "shopping", "food", "fuel", "gas", "fare", "meralco", "lazada", "shopee", "consumer"),
    "finance": ("bank", "loan", "credit", "finance", "rate", "inflation", "peso", "bsp", "gcash", "maya", "salary"),
    "technology": ("technology", "ai", "app", "iphone", "android", "smartphone", "internet", "telecom", "globe", "smart"),
    "livelihood": ("job", "salary", "school", "tuition", "transport", "housing", "health", "hospital", "utility", "electricity"),
}

AD_MATERIAL_SCHEMA = """
"ad_material_elements": {
  "hot_keyword": "native trend keyword in local language or English",
  "context": "grounded context for the creative planner",
  "emotion": "consumer emotion to tap into",
  "target_group": "specific audience segment",
  "demand_type": "loan or finance demand type",
  "pain_point": "specific cash or life pain point",
  "hot_time_window": "usable timing window",
  "language_tone": "local and compliant copy tone",
  "convert_incentive": "conversion incentive that avoids guarantees",
  "content_form": "recommended creative format",
  "user_budget_level": "Small|Medium|Large or similar",
  "taboo_keyword": "risky claims to avoid",
  "spread_motivation": "why users would notice or share"
}
""".strip()

TWITTER_TREND_COUNTRY_SLUGS: dict[str, str] = {
    "ID": "indonesia",
    "MX": "mexico",
    "PH": "philippines",
    "PK": "pakistan",
    "TH": "thailand",
    "US": "united-states",
}

TWITTER_TREND_TOPIC_TERMS: dict[str, tuple[str, ...]] = {
    **GOOGLE_TRENDS_TOPIC_TERMS,
    "entertainment": (
        *GOOGLE_TRENDS_TOPIC_TERMS["entertainment"],
        "bts",
        "bini",
        "sb19",
        "kpop",
        "concert",
        "album",
    ),
}

TWITTER_TREND_HISTORY_TARGET_HOURS = 12
TWITTER_TREND_HISTORY_TABLE_KEYS = (
    "table1",
    "table2",
    "table3",
    "table4",
    "table5",
    "table6",
    "table7",
    "table8",
)
TWITTER_TREND_STATISTICS_PERIODS: tuple[tuple[int, str], ...] = (
    (1, "last 24 hours"),
    (7, "last 7 days"),
    (30, "last 30 days"),
)


def _split_platforms(platforms: str | Iterable[str] | None) -> tuple[str, ...]:
    if platforms is None:
        requested = AiPublicTrendsConfig.DEFAULT_PLATFORMS
    elif isinstance(platforms, str):
        requested = tuple(platforms.split(","))
    else:
        requested = tuple(platforms)
    normalized = tuple(item.strip().lower() for item in requested if item and item.strip())
    return tuple(dict.fromkeys(normalized)) or AiPublicTrendsConfig.DEFAULT_PLATFORMS


def _extract_json_array(text: str) -> list[Any]:
    cleaned = (text or "").strip()
    fenced_match = re.search(r"```(?:json)?\s*(.*?)\s*```", cleaned, flags=re.DOTALL | re.IGNORECASE)
    if fenced_match:
        cleaned = fenced_match.group(1).strip()
    elif cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        payload = json.loads(cleaned)
    except json.JSONDecodeError:
        payload = _extract_first_json_array_fragment(cleaned)
        if payload is None:
            raise ValueError("Grounded response did not return a JSON array.")
    if not isinstance(payload, list):
        raise ValueError("Grounded response must be a JSON array.")
    return payload


def _extract_first_json_array_fragment(text: str) -> list[Any] | None:
    start = text.find("[")
    if start < 0:
        return None
    depth = 0
    in_string = False
    escaping = False
    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escaping:
                escaping = False
            elif char == "\\":
                escaping = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
            continue
        if char == "[":
            depth += 1
        elif char == "]":
            depth -= 1
            if depth == 0:
                return json.loads(text[start : index + 1])
    return None


def _extract_json_ld_item_lists(html: str) -> list[dict[str, Any]]:
    item_lists: list[dict[str, Any]] = []
    script_pattern = re.compile(
        r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
        flags=re.IGNORECASE | re.DOTALL,
    )
    for match in script_pattern.finditer(html or ""):
        try:
            payload = json.loads(match.group(1).strip())
        except json.JSONDecodeError:
            continue
        candidates = payload if isinstance(payload, list) else [payload]
        item_lists.extend(
            candidate for candidate in candidates
            if isinstance(candidate, dict) and candidate.get("@type") == "ItemList"
        )
    return item_lists


def _twitter_trending_url(country_code: str, language: str = "en") -> str:
    country_slug = TWITTER_TREND_COUNTRY_SLUGS.get(country_code.upper().strip(), "worldwide")
    language_key = (language or "en").strip().lower() or "en"
    return f"https://www.twitter-trending.com/{country_slug}/{language_key}"


def _twitter_trending_statistics_url(country_code: str) -> str:
    country_slug = TWITTER_TREND_COUNTRY_SLUGS.get(country_code.upper().strip(), "worldwide")
    return f"https://www.twitter-trending.com/{country_slug}/statistics"


def _twitter_statistics_period_for_days(days: int) -> tuple[int, str]:
    requested = max(1, int(days or 1))
    for max_days, label in TWITTER_TREND_STATISTICS_PERIODS:
        if requested <= max_days:
            return max_days, label
    return TWITTER_TREND_STATISTICS_PERIODS[-1]


def _fetch_twitter_trending_html(url: str) -> str:
    response = requests.get(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0 Safari/537.36"
            ),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        },
        timeout=AiPublicTrendsConfig.REQUEST_TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    return response.text


def _fetch_twitter_statistics_html(url: str) -> str:
    return _fetch_twitter_trending_html(url)


def _strip_html(value: str) -> str:
    text = re.sub(r"<[^>]+>", " ", value or "")
    return " ".join(unescape(text).split())


def _parse_compact_number(value: str) -> float:
    text = (value or "").strip().lower().replace(",", "")
    if not text:
        return 0.0
    match = re.search(r"(\d+(?:\.\d+)?)\s*([kmb])?", text)
    if not match:
        return 0.0
    number = float(match.group(1))
    suffix = (match.group(2) or "").lower()
    multiplier = {
        "k": 1_000.0,
        "m": 1_000_000.0,
        "b": 1_000_000_000.0,
    }.get(suffix, 1.0)
    return number * multiplier


def _parse_twitter_statistics_rows(html: str, period_label: str) -> list[dict[str, Any]]:
    section_pattern = re.compile(
        r'<div class="tablo_s_baslik">.*?</span>\s*(?P<label>.*?)</div>(?P<body>.*?)(?=<div class="tablo_s_b">|<div id="advert_4">|<div id="advert_630">|Copyright)',
        flags=re.IGNORECASE | re.DOTALL,
    )
    row_pattern = re.compile(
        r'<div class="tablo_so_siralama"(?P<attrs>[^>]*)>.*?'
        r'<span class="tablo_so_sira_no">(?P<rank>.*?)</span>\s*'
        r'<span class="tablo_so_volume">(?P<volume>.*?)</span>\s*'
        r'<span class="tablo_so_word">(?P<word>.*?)</span>',
        flags=re.IGNORECASE | re.DOTALL,
    )
    attr_pattern = re.compile(r'(?P<name>data-src|data-title|title)="(?P<value>[^"]*)"', flags=re.IGNORECASE)
    for section_match in section_pattern.finditer(html or ""):
        label = _strip_html(section_match.group("label")).lower()
        if label != period_label.lower():
            continue
        rows: list[dict[str, Any]] = []
        for row_match in row_pattern.finditer(section_match.group("body")):
            attrs = {
                attr_match.group("name").lower(): unescape(attr_match.group("value"))
                for attr_match in attr_pattern.finditer(row_match.group("attrs") or "")
            }
            title = _strip_html(row_match.group("word") or attrs.get("data-src", ""))
            volume_text = _strip_html(row_match.group("volume"))
            if not title or title == "-":
                continue
            try:
                rank = int(_strip_html(row_match.group("rank")))
            except ValueError:
                rank = len(rows) + 1
            volume = _parse_compact_number(volume_text)
            rows.append(
                {
                    "position": rank,
                    "name": title,
                    "Tweet Count": volume,
                    "url": f"https://twitter.com/search?q={quote_plus(title)}",
                    "statistics_period": period_label,
                    "statistics_timestamp": attrs.get("data-title") or attrs.get("title") or "",
                }
            )
        return rows
    return []


def _twitter_trend_count(raw_item: dict[str, Any]) -> float:
    for key in ("Tweet Count", "tweet_count", "tweetCount", "tweets"):
        value = raw_item.get(key)
        if value is None or value == "":
            continue
        try:
            return float(value)
        except (TypeError, ValueError):
            continue
    return 0.0


def _twitter_trend_matches_topic(title: str, topic: HotTopic | None) -> bool:
    if topic is None:
        return True
    text = title.lower()
    tokens = set(re.findall(r"[a-z0-9]+", text))
    for term in TWITTER_TREND_TOPIC_TERMS.get(topic.key, ()):
        normalized = term.lower().strip()
        if not normalized:
            continue
        if " " in normalized and normalized in text:
            return True
        if normalized in tokens:
            return True
    return False


def _twitter_trend_hot_score(rank: int, tweet_count: float) -> float:
    rank_score = max(20.0, 100.0 - ((max(1, rank) - 1) * 1.5))
    metric_bonus = min(6.0, tweet_count / 10.0) if tweet_count > 0 else 0.0
    return round(min(100.0, rank_score + metric_bonus), 2)


def _twitter_trending_snapshot_label(timestamp_seconds: int | float, *, now_ts: float | None = None) -> str:
    current_ts = now_ts if now_ts is not None else time.time()
    diff_seconds = max(0.0, current_ts - float(timestamp_seconds))
    minutes = max(1, int(diff_seconds // 60))
    if 0 < minutes < 32:
        minutes = max(1, minutes // 1.5)
    if minutes >= 60:
        hours = max(1, round(minutes / 60))
        return f"{hours} hour ago" if hours == 1 else f"{hours} hours ago"
    return f"{minutes} minute ago" if minutes == 1 else f"{minutes} minutes ago"


def _decode_twitter_trending_entry(raw_value: Any) -> tuple[str, float, str]:
    if isinstance(raw_value, str):
        try:
            payload = json.loads(raw_value)
        except json.JSONDecodeError as exc:
            raise RuntimeError("twitter-trending.com trends payload contained invalid JSON row data.") from exc
    elif isinstance(raw_value, list):
        payload = raw_value
    else:
        raise RuntimeError("twitter-trending.com trends payload row had an unsupported type.")
    if not payload:
        return "", 0.0, ""
    encoded_title = str(payload[0] or "").strip()
    title = unquote_plus(encoded_title).strip()
    metric_raw = payload[1] if len(payload) > 1 else 0
    try:
        metric = float(metric_raw or 0)
    except (TypeError, ValueError):
        metric = 0.0
    query = str(payload[2] or encoded_title).strip() if len(payload) > 2 else encoded_title
    return title, metric, query


def _render_twitter_trending_state(url: str) -> str:
    timeout_ms = max(25, AiPublicTrendsConfig.REQUEST_TIMEOUT_SECONDS) * 1000

    def _capture(page: Any) -> str:
        page.wait_for_function(
            "() => typeof window.trends === 'string' && window.trends.includes('table8')",
            timeout=timeout_ms,
        )
        return str(page.evaluate("window.trends") or "").strip()

    payload = run_with_playwright_page(
        url=url,
        timeout_seconds=AiPublicTrendsConfig.REQUEST_TIMEOUT_SECONDS,
        action=_capture,
        timeout_error_prefix="twitter-trending.com history fetch timed out",
        runtime_error_prefix="twitter-trending.com history fetch failed via Playwright",
    )
    if not payload:
        raise RuntimeError("twitter-trending.com history page did not expose window.trends.")
    return payload


def _select_twitter_trending_history_table(trends_payload: dict[str, Any]) -> tuple[str, dict[str, Any], str, int]:
    now_ts = time.time()
    candidates: list[tuple[float, float, str, dict[str, Any], int]] = []
    for table_key in TWITTER_TREND_HISTORY_TABLE_KEYS:
        table_payload = trends_payload.get(table_key)
        if not isinstance(table_payload, dict):
            continue
        info = table_payload.get("info")
        trends = table_payload.get("trends")
        if not isinstance(info, dict) or not isinstance(trends, dict) or not trends:
            continue
        timestamp_raw = info.get("timestamps")
        try:
            timestamp_seconds = int(timestamp_raw)
        except (TypeError, ValueError):
            continue
        age_hours = max(0.0, (now_ts - timestamp_seconds) / 3600.0)
        rounded_age = round(age_hours)
        candidates.append(
            (
                abs(age_hours - TWITTER_TREND_HISTORY_TARGET_HOURS),
                abs(rounded_age - TWITTER_TREND_HISTORY_TARGET_HOURS),
                table_key,
                table_payload,
                timestamp_seconds,
            )
        )
    if not candidates:
        raise RuntimeError("twitter-trending.com history payload did not include usable trend tables.")
    candidates.sort(key=lambda item: (item[1], item[0], item[2]))
    _, _, selected_key, selected_payload, selected_timestamp = candidates[0]
    label = _twitter_trending_snapshot_label(selected_timestamp, now_ts=now_ts)
    return selected_key, selected_payload, label, selected_timestamp


def _model_to_dict(value: Any) -> dict[str, Any]:
    if hasattr(value, "model_dump"):
        return value.model_dump()
    if hasattr(value, "dict"):
        return value.dict()
    return dict(value or {})


def _normalize_trend_key(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (value or "").lower())


def _trend_name_from_raw(raw_item: Any) -> str:
    if not isinstance(raw_item, dict):
        return ""
    return str(raw_item.get("name") or raw_item.get("title") or "").strip()


def _trend_ad_elements(platform: str, title: str, market: str, topic: HotTopic | None) -> dict[str, str]:
    topic_text = f"（{topic.label_cn}）" if topic else ""
    if platform == "facebook":
        return {
            "market": market.upper(),
            "hot_keyword": title[:80],
            "context": f"Facebook热点{topic_text}：{title}",
            "emotion": "及时关注、好奇、讨论欲",
            "target_group": "关注当下热点的移动端用户",
            "demand_type": "通用现金需求",
            "pain_point": "围绕当前热点事件产生的短期资金或消费需求",
            "hot_time_window": "未来24-72小时",
            "language_tone": "自然中文，直接清楚，注意合规",
            "convert_incentive": "申请快、费用透明、流程简单",
            "content_form": "热点反应型图文或短视频",
            "user_budget_level": "小额-中额",
            "taboo_keyword": "100%通过, 不看征信, 免费拿钱, 保证放款, 隐藏费用",
            "spread_motivation": "因为话题正在 Facebook 上被大量讨论和转发",
        }
    topic_text_en = f" ({topic.label_cn})" if topic else ""
    label = {
        "x": "X/Twitter",
        "google": "Google Trends",
    }.get(platform, "Public Web")
    return {
        "market": market.upper(),
        "hot_keyword": title[:80],
        "context": f"{label} public trend{topic_text_en}: {title}",
        "emotion": "Timely social attention and curiosity",
        "target_group": "Mobile-first consumers following current trends",
        "demand_type": "General Cash Loan",
        "pain_point": "Short-term cash needs around a current social moment",
        "hot_time_window": "Next 24-72 hours",
        "language_tone": "Local, practical, and compliant",
        "convert_incentive": "Fast application, transparent fees, flexible repayment",
        "content_form": "Trend reaction short-video creative",
        "user_budget_level": "Small-Medium",
        "taboo_keyword": "100% approved, no checking, free money, guaranteed loan, hidden fee",
        "spread_motivation": "Timely relevance from public trend signals",
    }


def _build_facebook_title_prompt(
    *,
    country_code: str,
    country_name: str,
    days: int,
    limit: int,
    topic: HotTopic | None,
) -> str:
    topic_instruction = (
        f"主题限制：{topic.label_cn}（{topic.key}），优先返回明确属于该主题、适合 Facebook 讨论或传播的热点标题。"
        if topic
        else "主题限制：所有领域，不做主题过滤。"
    )
    return f"""
你是一位公开网络趋势情报搜集员。

请使用 Google Search grounding，在公开网络中寻找 {country_name}（{country_code}）过去 {days} 天内适合 Facebook 传播、讨论、评论或广告借势的 {limit} 个热点候选标题。

要求：
1. 不依赖 Facebook 官方榜单。
2. 强 Facebook 证据优先：公开网页明确说明该话题在 Facebook 上爆火、疯传、被大量分享、被大量讨论。
3. 如果强 Facebook 证据不足，也可以纳入菲律宾本地近期高热新闻、公共事件、娱乐、体育、消费、科技、民生话题，只要它自然适合 Facebook 用户讨论或广告素材借势。
4. 标题阶段只负责扩大候选池，不要因为证据不完美而过度保守；证据强弱会由下游再次核验。
5. 只返回简短标题列表，不要返回 JSON，不要解释，不要写前言或结语。
6. {topic_instruction}

输出格式要求：
- 每行一个标题
- 不要编号
- 不要 markdown
- 不要额外说明
- 不要返回重复标题
""".strip()


def _looks_like_meta_response(text: str) -> bool:
    lowered = (text or "").strip().lower()
    meta_prefixes = (
        "以下是",
        "以下内容",
        "这里是",
        "these are",
        "here are",
        "the following",
    )
    meta_markers = (
        "facebook 上最热门",
        "facebook hottest",
        "facebook trends",
        "discussion topics",
        "讨论话题",
    )
    return any(lowered.startswith(prefix) for prefix in meta_prefixes) or any(marker in lowered for marker in meta_markers)


def _extract_facebook_title_candidates(text: str, limit: int) -> list[str]:
    candidates: list[str] = []
    seen: set[str] = set()
    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        line = re.sub(r"^[-*•\d\.\)\s]+", "", line).strip()
        line = re.sub(r"\s*\[cite:.*$", "", line, flags=re.IGNORECASE).strip()
        if not line or len(line) < 3:
            continue
        if any(marker in line.lower() for marker in ("output", "json", "title:", "summary:", "url:")):
            continue
        if _looks_like_meta_response(line):
            continue
        normalized = _normalize_trend_key(line)
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        candidates.append(line)
        if len(candidates) >= max(1, limit):
            break
    return candidates


def _build_facebook_evidence_prompt(
    *,
    title: str,
    country_code: str,
    country_name: str,
    market: str,
    days: int,
    rank: int,
    topic: HotTopic | None,
) -> str:
    topic_instruction = (
        f"主题限制：{topic.label_cn}（{topic.key}）。"
        if topic
        else "主题限制：所有领域。"
    )
    return f"""
你是一位广告工作流中的公开网络趋势情报搜集员。

请针对下面这个候选 Facebook 热点，用 Google Search grounding 找到最能证明它在 {country_name}（{country_code}）过去 {days} 天内属于 Facebook 热点的公开网页证据，并补全基础字段。

候选标题：{title}
排序位置：第 {rank} 名
市场：{market.upper()}
{topic_instruction}

硬性要求：
1. 证据必须明确提到 Facebook、Facebook post、Facebook page、Facebook users、viral on Facebook、shared on Facebook、Facebook discussion 等 Facebook 信号。
2. 必须有原文地址。
3. 如果找不到足够证据，请返回空字符串字段，不要编造。
4. TITLE、SUMMARY、EVIDENCE 请直接输出中文，简洁自然，可直接给中文运营同学使用。
5. 只输出下面这种纯文本键值格式，不要 JSON，不要 markdown，不要解释：

TITLE: ...
SUMMARY: ...
URL: ...
PUBLISHER: ...
EVIDENCE: ...
HOT_REASON: ...
HEAT: ...
""".strip()


def _build_facebook_batch_evidence_prompt(
    *,
    titles: list[str],
    country_code: str,
    country_name: str,
    market: str,
    days: int,
    topic: HotTopic | None,
) -> str:
    topic_instruction = (
        f"主题限制：{topic.label_cn}（{topic.key}）。"
        if topic
        else "主题限制：所有领域。"
    )
    title_lines = "\n".join(f"- {title}" for title in titles)
    return f"""
你是一位广告工作流中的公开网络趋势情报搜集员。

下面是一组候选 Facebook 热点标题。请使用 Google Search grounding，为每个标题寻找最能证明它在 {country_name}（{country_code}）过去 {days} 天内属于 Facebook 热点的公开网页证据，并补全基础字段。

候选标题列表：
{title_lines}

市场：{market.upper()}
{topic_instruction}

硬性要求：
1. 证据必须明确提到 Facebook、Facebook post、Facebook page、Facebook users、viral on Facebook、shared on Facebook、Facebook discussion 等 Facebook 信号。
2. 每个标题都必须尽量给出原文地址。
3. 如果找不到足够证据，请返回空字符串字段，不要编造。
4. TITLE、SUMMARY、EVIDENCE 请直接输出中文，简洁自然，可直接给中文运营同学使用。
5. 只输出下面这种纯文本多段格式，不要 JSON，不要 markdown，不要解释：

===ITEM===
INPUT_TITLE: <候选标题原文>
TITLE: ...
SUMMARY: ...
URL: ...
PUBLISHER: ...
EVIDENCE: ...
HOT_REASON: ...
HEAT: ...

===ITEM===
INPUT_TITLE: <候选标题原文>
TITLE: ...
SUMMARY: ...
URL: ...
PUBLISHER: ...
EVIDENCE: ...
HOT_REASON: ...
HEAT: ...
""".strip()


def _parse_keyed_text_block(text: str) -> dict[str, str]:
    parsed: dict[str, str] = {}
    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line or ":" not in line:
            continue
        key, value = line.split(":", 1)
        normalized_key = key.strip().lower()
        if normalized_key in {"input_title", "title", "summary", "url", "publisher", "evidence", "heat", "hot_reason"}:
            parsed[normalized_key] = value.strip()
    return parsed


def _parse_facebook_batch_evidence_text(text: str) -> list[dict[str, str]]:
    blocks: list[dict[str, str]] = []
    current_lines: list[str] = []
    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if line == "===ITEM===":
            if current_lines:
                parsed = _parse_keyed_text_block("\n".join(current_lines))
                if parsed:
                    blocks.append(parsed)
                current_lines = []
            continue
        if line:
            current_lines.append(line)
    if current_lines:
        parsed = _parse_keyed_text_block("\n".join(current_lines))
        if parsed:
            blocks.append(parsed)
    return blocks


def _facebook_heat_score(value: str, rank: int) -> float:
    match = re.search(r"(\d+(?:\.\d+)?)", value or "")
    if match:
        score = float(match.group(1))
        if score > 100:
            score = 100.0
        return max(1.0, score)
    return round(max(1.0, 100.0 - ((max(1, rank) - 1) * 4.0)), 2)


def _chunked(values: list[str], size: int) -> list[list[str]]:
    chunk_size = max(1, size)
    return [values[index : index + chunk_size] for index in range(0, len(values), chunk_size)]


def _first_grounding_source(*source_groups: list[dict[str, str]]) -> dict[str, str]:
    for sources in source_groups:
        for source in sources:
            if isinstance(source, dict) and str(source.get("url") or "").strip():
                return source
    return {}


def _fetch_facebook_public_web_items(
    *,
    gemini: Any,
    country_code: str,
    country_name: str,
    market: str,
    topic: HotTopic | None,
    days: int,
    limit: int,
) -> tuple[list[AiPublicTrendItem], list[str], dict[str, Any]]:
    candidate_limit = max(1, AiPublicTrendsConfig.FACEBOOK_CANDIDATE_LIMIT)
    title_prompt = _build_facebook_title_prompt(
        country_code=country_code,
        country_name=country_name,
        days=days,
        limit=candidate_limit,
        topic=topic,
    )
    title_text, title_sources = gemini.grounded_search(
        title_prompt,
        temperature=0.2,
        max_output_tokens=min(1024, AiPublicTrendsConfig.MAX_OUTPUT_TOKENS),
        response_mime_type=None,
    )
    titles = _extract_facebook_title_candidates(title_text, candidate_limit)
    warnings: list[str] = []
    items: list[AiPublicTrendItem] = []
    all_sources: list[dict[str, str]] = list(title_sources)
    batch_evidence_texts: list[str] = []
    all_evidence_sources: list[dict[str, str]] = []
    parsed_blocks: list[dict[str, str]] = []
    title_fields: dict[str, dict[str, str]] = {}
    title_evidence_sources: dict[str, list[dict[str, str]]] = {}
    fallback_blocks: list[dict[str, str]] = []

    for title_batch in _chunked(
        titles,
        max(1, AiPublicTrendsConfig.FACEBOOK_EVIDENCE_BATCH_SIZE),
    ):
        batch_evidence_prompt = _build_facebook_batch_evidence_prompt(
            titles=title_batch,
            country_code=country_code,
            country_name=country_name,
            market=market,
            days=days,
            topic=topic,
        )
        batch_evidence_text, batch_evidence_sources = gemini.grounded_search(
            batch_evidence_prompt,
            temperature=0.2,
            max_output_tokens=min(4096, AiPublicTrendsConfig.MAX_OUTPUT_TOKENS),
            response_mime_type=None,
        )
        batch_evidence_texts.append(batch_evidence_text)
        all_evidence_sources.extend(batch_evidence_sources)
        all_sources.extend(batch_evidence_sources)

        batch_blocks = _parse_facebook_batch_evidence_text(batch_evidence_text)
        parsed_blocks.extend(batch_blocks)
        batch_titles = {_normalize_trend_key(title): title for title in title_batch}
        for block in batch_blocks:
            input_title = str(block.get("input_title") or "").strip()
            normalized_input_title = _normalize_trend_key(input_title)
            if normalized_input_title and normalized_input_title in batch_titles:
                title_fields.setdefault(normalized_input_title, block)
                title_evidence_sources.setdefault(normalized_input_title, batch_evidence_sources)
            else:
                fallback_blocks.append(block)

    fallback_index = 0
    for index, title in enumerate(titles, start=1):
        normalized_title = _normalize_trend_key(title)
        fields = title_fields.get(normalized_title)
        evidence_sources = title_evidence_sources.get(normalized_title) or []
        if fields is None and fallback_index < len(fallback_blocks):
            fields = fallback_blocks[fallback_index]
            evidence_sources = all_evidence_sources
            fallback_index += 1
        if fields is None:
            fields = {
                "input_title": title,
                "title": title,
                "summary": f"Facebook 候选热点：{title}",
                "evidence": "标题阶段召回的 Facebook 讨论/传播候选，证据待进一步核验。",
                "hot_reason": "适合作为 Facebook 热点素材候选。",
            }
            evidence_sources = all_evidence_sources or title_sources
            warnings.append(f"facebook enrichment used weak fallback evidence: {title}")
        fallback_source = _first_grounding_source(evidence_sources, all_evidence_sources, title_sources)
        explicit_url = str(fields.get("url") or "").strip()
        source_url = explicit_url or str(fallback_source.get("url") or "").strip()
        source_publisher = (
            str(fields.get("publisher") or "").strip()
            or str(fallback_source.get("title") or "Google Search").strip()
        )
        evidence = str(fields.get("evidence") or "").strip()
        summary = str(fields.get("summary") or "").strip() or evidence
        resolved_title = str(fields.get("title") or "").strip() or title
        if _looks_like_meta_response(resolved_title):
            resolved_title = title
        evidence_level = "strong" if explicit_url else "fallback" if source_url else "weak"
        if not source_url:
            warnings.append(f"facebook enrichment missing URL: {resolved_title}")
            continue
        output_rank = len(items) + 1
        item = AiPublicTrendItem(
            platform="facebook",
            country=country_code,
            rank=output_rank,
            title=resolved_title,
            summary=summary,
            hot_score=_facebook_heat_score(fields.get("heat", ""), index),
            confidence={"strong": 0.78, "fallback": 0.62, "weak": 0.45}[evidence_level],
            published_at=None,
            source={
                "name": source_publisher,
                "type": "google_search_grounding",
                "url": source_url,
                "publisher": source_publisher,
                "retrieved_at": datetime.now(timezone.utc).isoformat(),
                "evidence": evidence,
            },
            raw={
                "discovery_method": "public_web_backfill",
                "backfill_reason": "title candidate plus grounded public-web evidence",
                "ranking_source_rank": index,
                "evidence_level": evidence_level,
                "fallback_source_url": str(fallback_source.get("url") or ""),
                "fallback_source_title": str(fallback_source.get("title") or ""),
                "ad_material_elements": _trend_ad_elements("facebook", resolved_title, market, topic),
                "title_candidate_text": title,
                "evidence_text": json.dumps(fields, ensure_ascii=False),
            },
        )
        if not _item_has_facebook_signal(item):
            warnings.append(f"Skipped non-Facebook public-web item: {resolved_title}")
            continue
        items.append(item)
        if len(items) >= max(1, limit):
            break
    output = {
        "prompt_platform": "facebook",
        "raw_text": title_text,
        "raw_payload": titles,
        "grounding_sources": title_sources,
        "repair_raw_text": "\n\n".join(batch_evidence_texts),
        "repair_raw_payload": parsed_blocks,
        "repair_grounding_sources": all_evidence_sources,
        "usable_items_count": len(items),
        "warnings": warnings,
    }
    return items, warnings, output


def _fetch_twitter_trending_items(
    *,
    country_code: str,
    market: str,
    topic: HotTopic | None,
    days: int,
    limit: int,
    language: str = "en",
    fetch_html: Any | None = None,
) -> tuple[list[AiPublicTrendItem], list[str], dict[str, Any]]:
    url = _twitter_trending_statistics_url(country_code)
    retrieved_at = datetime.now(timezone.utc).isoformat()
    source_page_url = url
    country_name = get_market_profile(market).get("country_name_en", country_code)
    warnings: list[str] = []
    items: list[AiPublicTrendItem] = []
    filtered_out = 0
    period_days, snapshot_label = _twitter_statistics_period_for_days(days)
    snapshot_key = f"statistics:{snapshot_label}"
    published_at: str | None = None
    html = fetch_html(url) if fetch_html else _fetch_twitter_statistics_html(url)
    raw_items = _parse_twitter_statistics_rows(html, snapshot_label)
    if not raw_items:
        raise RuntimeError(f"twitter-trending.com statistics page did not expose rows for {snapshot_label}.")
    for raw_item in raw_items:
        if not isinstance(raw_item, dict):
            continue
        title = str(raw_item.get("name") or "").strip()
        if not title:
            continue
        if not _twitter_trend_matches_topic(title, topic):
            filtered_out += 1
            continue
        try:
            rank = int(raw_item.get("position") or len(items) + 1)
        except (TypeError, ValueError):
            rank = len(items) + 1
        tweet_count = _twitter_trend_count(raw_item)
        timestamp_raw = str(raw_item.get("statistics_timestamp") or "").strip()
        if timestamp_raw and timestamp_raw.isdigit() and not published_at:
            published_at = datetime.fromtimestamp(int(timestamp_raw), tz=timezone.utc).isoformat()
        search_url = str(raw_item.get("url") or "").strip() or url
        evidence = (
            f"{title} is ranked #{rank} in the {snapshot_label} "
            f"twitter-trending.com {country_name} X/Twitter statistics ranking."
        )
        items.append(
            AiPublicTrendItem(
                platform="x",
                country=country_code,
                rank=rank,
                title=title,
                summary=evidence,
                hot_score=_twitter_trend_hot_score(rank, tweet_count),
                confidence=0.9,
                published_at=published_at,
                source={
                    "name": "Twitter Trending",
                    "type": "trend_page",
                    "url": search_url,
                    "publisher": "twitter-trending.com",
                    "retrieved_at": retrieved_at,
                    "evidence": evidence,
                },
                raw={
                    "discovery_method": "public_ranking",
                    "ranking_item": raw_item,
                    "ranking_source_rank": rank,
                    "ranking_source_url": url,
                    "trend_search_url": search_url,
                    "tweet_count": tweet_count,
                    "period_days": period_days,
                    "statistics_period": snapshot_label,
                    "ranking_snapshot_label": snapshot_label,
                    "ranking_snapshot_key": snapshot_key,
                    "ranking_snapshot_at": published_at,
                    "ad_material_elements": _trend_ad_elements("x", title, market, topic),
                },
            )
        )
        if len(items) >= max(1, limit):
            break
    if topic is not None and filtered_out:
        warnings.append(f"x twitter-trending.com topic filter kept {len(items)} item(s), filtered out {filtered_out} ranking item(s).")
    output = {
        "prompt_platform": "x",
        "raw_text": "",
        "raw_payload": raw_items,
        "grounding_sources": [{"url": source_page_url, "title": "twitter-trending.com"}],
        "repair_raw_text": "",
        "repair_raw_payload": [],
        "repair_grounding_sources": [],
        "usable_items_count": len(items),
        "warnings": warnings,
        "source": {
            "url": url,
            "country": country_name,
            "snapshot_label": snapshot_label,
            "snapshot_key": snapshot_key,
            "snapshot_at": published_at,
            "period_days": period_days,
        },
    }
    return items, warnings, output


def _trend_matches_topic(trend: GoogleTrendItem, topic: HotTopic | None) -> bool:
    if topic is None:
        return True
    terms = GOOGLE_TRENDS_TOPIC_TERMS.get(topic.key, ())
    if not terms:
        return True
    text = trend.content.lower()
    return any(term in text for term in terms)


def _google_trend_to_item(
    trend: GoogleTrendItem,
    rank: int,
    country_code: str,
    market: str,
    topic: HotTopic | None,
    category_id: str | None = None,
    category_label: str | None = None,
) -> AiPublicTrendItem:
    summary = (
        trend.news_items[0].title
        if trend.news_items
        else f"{trend.title} is trending on Google Trends with approximately {trend.approx_traffic or 'unknown'} searches."
    )
    evidence = f"Google Trends approx traffic: {trend.approx_traffic or 'unknown'}."
    if trend.news_items:
        related = "; ".join(f"{item.source}: {item.title}" for item in trend.news_items[:3] if item.title)
        if related:
            evidence = f"{evidence} Related coverage: {related}"
    return AiPublicTrendItem(
        platform="google",
        country=country_code,
        rank=rank,
        title=trend.title,
        summary=summary,
        hot_score=round(max(1.0, 101.0 - float(rank or 1)), 2),
        confidence=0.95,
        published_at=trend.published_at.isoformat() if trend.published_at else None,
        source={
            "name": "Google Trends Daily Search Trends",
            "type": "trend_page",
            "url": trend.url,
            "publisher": "Google Trends",
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
            "evidence": evidence,
        },
        raw={
            "discovery_method": "official_ranking",
            "ranking_source_rank": rank,
            "approx_traffic": trend.approx_traffic,
            "google_trends_category_id": category_id or "",
            "google_trends_category_label": category_label or "",
            "picture": trend.picture,
            "picture_source": trend.picture_source,
            "news_items": [item.__dict__ for item in trend.news_items],
            "ad_material_elements": _trend_ad_elements("google", trend.title, market, topic),
        },
    )


def _fetch_google_trends_items(
    *,
    country_code: str,
    market: str,
    topic: HotTopic | None,
    days: int,
    limit: int,
    category_id: str | None = None,
    client: GoogleTrendsUiClient | None = None,
) -> tuple[list[AiPublicTrendItem], list[str], dict[str, Any]]:
    ui_client = client or GoogleTrendsUiClient()
    hours = google_trends_hours_for_days(days)
    category_label = google_trends_category_label(category_id)
    trends = ui_client.fetch(country_code, hours=hours, limit=max(1, limit), category=category_id)
    warnings: list[str] = []
    days_warning = google_trends_days_warning(days)
    if days_warning:
        warnings.append(days_warning)
    cutoff = datetime.now(timezone.utc) - timedelta(days=max(1, days))
    time_filtered = [
        trend
        for trend in trends
        if trend.published_at is None or trend.published_at >= cutoff
    ]
    filtered = time_filtered if category_id else [trend for trend in time_filtered if _trend_matches_topic(trend, topic)]
    if category_id and len(filtered) < max(1, limit):
        warnings.append(
            f"Google Trends UI returned {len(filtered)} items for category {category_label or category_id}; returned fewer than requested."
        )
    elif topic is not None and len(filtered) < max(1, limit):
        warnings.append(f"Google Trends UI returned {len(filtered)} items after topic filter {topic.label_cn}; returned fewer than requested.")
    selected = filtered[: max(1, limit)]
    items = [
        _google_trend_to_item(
            trend,
            rank=index,
            country_code=country_code,
            market=market,
            topic=topic,
            category_id=category_id,
            category_label=category_label,
        )
        for index, trend in enumerate(selected, start=1)
    ]
    output = {
        "prompt_platform": "google",
        "raw_text": "",
        "raw_payload": [
            {
                "title": trend.title,
                "approx_traffic": trend.approx_traffic,
                "published_at": trend.published_at.isoformat() if trend.published_at else None,
                "news_items": [item.__dict__ for item in trend.news_items],
                "raw": trend.raw,
            }
            for trend in selected
        ],
        "grounding_sources": [{"url": ui_client.build_url(country_code, hours=hours, category=category_id), "title": "Google Trends UI"}],
        "repair_raw_text": "",
        "repair_raw_payload": [],
        "repair_grounding_sources": [],
        "usable_items_count": len(items),
        "source": {
            "url": ui_client.build_url(country_code, hours=hours, category=category_id),
            "category": category_id or "",
            "category_label": category_label or "",
        },
        "warnings": warnings,
    }
    return items, warnings, output

def _source_policy_lines(platform: str, *, allow_backfill: bool) -> list[str]:
    source_hosts = ", ".join(ALLOWED_SOURCE_HOSTS[platform])
    if AiPublicTrendsConfig.STRICT_OFFICIAL_SOURCES:
        return [
            f"Allowed source domains for this request: {source_hosts}",
            "Do not use news sites, blogs, aggregators, or third-party tracking sites as sources.",
            "If a platform has weak public evidence, return fewer items instead of inventing data.",
        ]
    if platform == "facebook":
        return [
            "Use credible public web pages that explicitly describe what is hottest, viral, or heavily shared on Facebook in the target country.",
            "facebook.com pages are helpful when available, but they are not required for this request.",
            "Every accepted item must make the Facebook connection explicit in source.evidence or summary.",
            "Prefer stronger Facebook heat signals over generic public-news popularity.",
            "Never invent facts, URLs, publishers, rankings, or metrics.",
        ]
    if not allow_backfill:
        if platform == "x":
            return [
                f"Allowed public ranking source domains for this request: {source_hosts}",
                "Use pages that list multiple current Philippines X/Twitter trends, hashtags, or ranked topics.",
                "Do not use unrelated news articles, blogs, or publisher pages as standalone results.",
                "If public ranking evidence is weak or unavailable, return fewer items instead of inventing data.",
            ]
        return [
            f"Allowed ranking source domains for this request: {source_hosts}",
            "Do not use news sites, blogs, aggregators, publisher pages, or general web articles as standalone results.",
            "If the platform ranking is weak or unavailable, return fewer items instead of backfilling from public web.",
        ]
    return [
        f"Prefer official/platform source domains first: {source_hosts}",
        (
            "If official/platform evidence is weak or incomplete, use Google Search grounding to backfill "
            "from credible public web evidence such as reputable news, publisher pages, or high-signal public pages."
        ),
        "When backfilling from non-official sources, keep platform as the target platform and explain the evidence in source.evidence.",
        "Never invent facts, URLs, publishers, rankings, or metrics.",
    ]


def _platform_allows_public_web_backfill(platform: str, topic: HotTopic | None) -> bool:
    return topic is not None or platform == "facebook"


def _platform_prefers_public_web_first(platform: str) -> bool:
    return platform == "facebook"


def _build_prompt(
    *,
    country_code: str,
    country_name: str,
    market: str,
    platform: str,
    days: int,
    limit: int,
    topic: HotTopic | None = None,
) -> str:
    if platform == "facebook":
        retrieved_at = datetime.now(timezone.utc).isoformat()
        topic_instruction = (
            f"主题限制：{topic.label_cn}（{topic.key}）。仅保留明确属于这个主题的 Facebook 热点。"
            if topic
            else "主题限制：所有领域，不做主题过滤。"
        )
        return f"""
你是一位广告工作流中的公开网络趋势情报搜集员。

请使用 Google Search grounding，在公开网络中查找菲律宾（PH）过去 {days} 天内 Facebook 最热的 {limit} 个话题。

任务目标：
1. 不依赖 facebook.com 官方榜单，直接从 public web 中寻找“明确被描述为 Facebook 上最火、最热、疯传、爆火、广泛传播、广泛讨论”的话题。
2. 优先选择有明确 Facebook 关联信号的话题，例如页面正文、标题、摘要或证据中明确提到 Facebook、Facebook page、Facebook post、Facebook users、viral on Facebook、shared on Facebook 等。
3. 只保留能够证明“这是 Facebook 热点”的项目，不要返回仅仅是一般新闻热点、全网热点、Google 热点或 X 热点。
4. 按当前热度从高到低排序，返回最热的前 {limit} 个项目。
5. 如果公开网络中找不到足够的 {limit} 个高置信 Facebook 热点，可以少返回，但不要编造。

检索范围：
- 国家：Philippines (PH)
- 时间窗口：过去 {days} 天
- 平台目标：Facebook
- {topic_instruction}

输出要求：
- 只输出严格 JSON 数组
- 不能输出 markdown
- 不能输出解释文字
- 必须以 `[` 开头，以 `]` 结尾

每个 JSON item 都必须包含以下字段：
{{
  "platform": "facebook",
  "country": "PH",
  "topic": "{topic.key if topic else ''}",
  "topic_label": "{topic.label_cn if topic else ''}",
  "discovery_method": "public_web_backfill|public_ranking|official_ranking",
  "backfill_reason": "为什么它被判定为 Facebook 热点",
  "ranking_source_rank": 1,
  "rank": 1,
  "title": "话题标题",
  "summary": "这个话题为什么在 Facebook 上热，以及为什么值得广告创意关注",
  "hot_score": 0,
  "confidence": 0.0,
  "published_at": null,
  "source": {{
    "name": "来源页面名称",
    "type": "google_search_grounding|trend_page|news_page|publisher_page|other",
    "url": "https://原文地址",
    "publisher": "发布方",
    "retrieved_at": "{retrieved_at}",
    "evidence": "必须明确说明它为什么是 Facebook 热点，引用或转述公开网页证据"
  }},
  {AD_MATERIAL_SCHEMA}
}}

额外硬性规则：
- 每条都必须有原文地址 source.url
- 每条都必须有可用于本项目基本功能的 ad_material_elements
- 每条都必须在 source.evidence 或 summary 中明确体现 Facebook 关联
- hot_score 必须体现热度高低，越热分越高
- rank 必须和热度排序一致，1 表示最热
- 不要返回重复项目
- 不要返回没有 Facebook 明确信号的项目

Market key for downstream records: {market}.
""".strip()

    topic_text = topic.lens_en if topic else "consumer finance, mobile wallet, loan, shopping, cost of living, entertainment, technology"
    allow_backfill = _platform_allows_public_web_backfill(platform, topic)
    public_web_first = _platform_prefers_public_web_first(platform)
    topic_rule = (
        (
            (
                f"- Topic filter: {topic.label_cn} ({topic.key}). Find the hottest public-web Facebook topics first, "
                "then keep only items that clearly match this domain."
            )
            if public_web_first
            else f"- Topic filter: {topic.label_cn} ({topic.key}). First collect the official/public {platform} ranking or trend list, then keep only ranked items that clearly match this domain. Return fewer than requested if there are not enough matches."
        )
        if topic
        else (
            (
                "- No topic filter is selected. Return the raw official/public comprehensive ranking for this platform, "
                "preserving the platform's own ordering as much as possible."
            )
            if not allow_backfill
            else (
                "- No topic filter is selected. Return the highest-heat comprehensive platform ranking you can find first. "
                "If public ranking pages are weak or incomplete, backfill from credible public web evidence about the "
                "most discussed public Facebook topics or pages in this country."
            )
        )
    )
    retrieved_at = datetime.now(timezone.utc).isoformat()
    source_label = PLATFORM_SOURCE_LABELS[platform]
    query_hint = PLATFORM_QUERY_HINTS[platform]
    source_policy = "\n".join(f"- {line}" for line in _source_policy_lines(platform, allow_backfill=allow_backfill))
    workflow_lines = (
        "\n".join(
            [
                "- Facebook-first workflow:",
                "  1. Search the public web for the hottest topics, creators, posts, fandom moments, incidents, or discussions that are explicitly described as viral, heavily shared, or highly discussed on Facebook in this country.",
                "  2. Prefer evidence that names Facebook directly in the page text, headline, snippet, or source.evidence.",
                "  3. If a public ranking/list page exists, use it. If not, assemble the strongest Facebook heat signals from credible public web coverage.",
                f"  4. Return the hottest {limit} usable Facebook trend items you can support with evidence. Use discovery_method=\"public_web_backfill\" when the item does not come from a ranking page.",
                "  5. Every Facebook item must explain the Facebook connection explicitly in source.evidence.",
            ]
        )
        if public_web_first
        else "\n".join(
            [
                "- Ranking-first workflow:",
                f"  1. Find an official or public {platform} ranking/trending page for {country_name} when available.",
                "  2. If no topic is selected, return the comprehensive ranking items from that page.",
                "  3. If a topic is selected, filter that ranking to matching items before doing any broader search.",
                (
                    f"  4. If the filtered ranking has fewer than {limit} usable items, backfill from credible public web evidence and mark those rows with discovery_method=\"public_web_backfill\" plus a short backfill_reason."
                    if allow_backfill
                    else f"  4. If the filtered ranking has fewer than {limit} usable items, return fewer items. Do not backfill just to reach the requested count."
                ),
            ]
        )
    )
    return f"""
You are a public-web trend intelligence collector for an advertising workflow.

Use Google Search grounding to find public web evidence for recent platform rankings and hot topics in {country_name} ({country_code}).
Target platform: {platform}.
Time window: last {days} day(s).
Business topic lens: {topic_text}.
Return at most {limit} usable trend items.

Rules:
- Use only public web evidence. Do not invent URLs, publishers, rankings, or facts.
- Search specifically for {source_label}.
- {query_hint}
{source_policy}
{topic_rule}
{workflow_lines}
- Every result item must use platform="{platform}".
- Every item must include a source object with url, publisher/name, type, retrieved_at, and evidence.
- Every item should include ad_material_elements so downstream creative generation can use it directly.
- You may use connected public web pages to fill missing summary, evidence, timing, and ad_material_elements fields for a ranking item.
- Prefer pages that explicitly show trending topics, trending searches, trending hashtags, trending creators, or trending discussions for {country_name}.
- For Facebook items, source.evidence must explicitly say why this topic is hot on Facebook, not just why it is generally newsworthy.
- Keep summaries concise and operationally useful for ad creative planning.
- Rank the final items by current heat. Put the hottest item first and assign hot_score so the final top {limit} items can be sorted reliably.
- Output a strict JSON array only. No markdown, no commentary.
- Start the response with `[` and end it with `]`.

JSON item schema:
{{
  "platform": "{platform}",
  "country": "{country_code}",
  "topic": "{topic.key if topic else ''}",
  "topic_label": "{topic.label_cn if topic else ''}",
  "discovery_method": "official_ranking|public_ranking|public_web_backfill",
  "backfill_reason": "",
  "ranking_source_rank": 1,
  "rank": 1,
  "title": "trend title",
  "summary": "why this is trending and why it matters",
  "hot_score": 0,
  "confidence": 0.0,
  "published_at": null,
  "source": {{
    "name": "source page name",
    "type": "google_search_grounding|trend_page|news_page|publisher_page|other",
    "url": "https://...",
    "publisher": "publisher name",
    "retrieved_at": "{retrieved_at}",
    "evidence": "short evidence quote or paraphrase from the source"
  }},
  {AD_MATERIAL_SCHEMA}
}}

Market key for downstream records: {market}.
""".strip()


def _build_repair_prompt(
    *,
    country_code: str,
    country_name: str,
    market: str,
    platform: str,
    days: int,
    limit: int,
    source_candidates: list[dict[str, str]],
    raw_payload: list[Any],
    raw_text: str = "",
    topic: HotTopic | None = None,
) -> str:
    topic_text = topic.lens_en if topic else "consumer finance, mobile wallet, loan, shopping, cost of living, entertainment, technology"
    topic_rule = (
        (
            f"- Topic filter: {topic.label_cn} ({topic.key}). Keep official/public ranking items that match this domain first; "
            "return fewer than requested when ranking matches are insufficient."
        )
        if topic
        else "- No topic filter is selected; repair or complete the comprehensive platform ranking items first."
    )
    retrieved_at = datetime.now(timezone.utc).isoformat()
    candidate_lines = "\n".join(
        f"- {item.get('title') or 'Untitled'} -> {item.get('url') or ''}"
        for item in source_candidates[:8]
    ) or "- none"
    raw_lines = "\n".join(
        f"- {json.dumps(item, ensure_ascii=False)}"
        for item in raw_payload[:8]
    ) or "- none"
    raw_text_excerpt = (raw_text or "").strip()
    if len(raw_text_excerpt) > 8000:
        raw_text_excerpt = f"{raw_text_excerpt[:5000]}\n... [truncated] ...\n{raw_text_excerpt[-2500:]}"
    raw_text_block = raw_text_excerpt or "none"
    allow_backfill = _platform_allows_public_web_backfill(platform, topic)
    source_policy = "\n".join(f"- {line}" for line in _source_policy_lines(platform, allow_backfill=allow_backfill))
    facebook_repair_rule = (
        "- For Facebook items, keep only rows whose summary or source.evidence makes the Facebook connection explicit."
        if platform == "facebook"
        else ""
    )
    return f"""
You are repairing partially extracted public trend data for an advertising workflow.

Use Google Search grounding again and supplement short labels, one-line trend mentions, or incomplete records into complete JSON items.

Target platform: {platform}
Country: {country_name} ({country_code})
Time window: last {days} day(s)
Topic lens: {topic_text}
Return at most {limit} items.

Source policy:
{source_policy}
{topic_rule}

Prefer these source candidates when they are relevant:
{candidate_lines}

The first-pass extraction was incomplete. Draft signals:
{raw_lines}

The first-pass raw text was:
{raw_text_block}

Requirements:
- Every result item must use platform="{platform}".
- Every item must include title, summary, hot_score, confidence, and a source object.
- Every item should include ad_material_elements for downstream creative planning.
- If a draft signal is only a tag or short sentence, use connected public web evidence to complete summary, source.evidence, timing, and ad_material_elements.
- Preserve discovery_method when present.
- When explicit public ranking pages are weak or incomplete, you may use public_web_backfill for credible high-heat public web evidence.
- Rank the final items by current heat and keep the hottest item first.
{facebook_repair_rule}
- Do not invent facts or URLs.
- Output only a JSON array.
- Start with `[` and end with `]`.

JSON item schema:
{{
  "platform": "{platform}",
  "country": "{country_code}",
  "topic": "{topic.key if topic else ''}",
  "topic_label": "{topic.label_cn if topic else ''}",
  "discovery_method": "official_ranking|public_ranking|public_web_backfill",
  "backfill_reason": "",
  "ranking_source_rank": 1,
  "rank": 1,
  "title": "trend title",
  "summary": "why this is trending and why it matters",
  "hot_score": 0,
  "confidence": 0.0,
  "published_at": null,
  "source": {{
    "name": "source page name",
    "type": "google_search_grounding|trend_page|publisher_page|other",
    "url": "https://...",
    "publisher": "publisher name",
    "retrieved_at": "{retrieved_at}",
    "evidence": "short evidence quote or paraphrase from the source"
  }},
  {AD_MATERIAL_SCHEMA}
}}

Market key for downstream records: {market}.
""".strip()


def _validate_items(
    payload: list[Any],
    *,
    country_code: str,
    platforms: tuple[str, ...],
    grounding_sources: list[dict[str, str]],
    allow_public_web_backfill: bool,
    require_platform_ranking_source: bool,
) -> tuple[list[AiPublicTrendItem], list[str]]:
    warnings: list[str] = []
    items: list[AiPublicTrendItem] = []
    platform_set = set(platforms)
    fallback_source_url = grounding_sources[0]["url"] if grounding_sources else ""
    fallback_source_name = grounding_sources[0].get("title", "Google Search") if grounding_sources else "Google Search"

    for index, raw_item in enumerate(payload):
        if isinstance(raw_item, str):
            platform = platforms[0] if len(platforms) == 1 else "other"
            item_payload = {
                "platform": platform,
                "country": country_code,
                "title": raw_item,
                "summary": "",
                "hot_score": 45,
                "confidence": AiPublicTrendsConfig.MIN_CONFIDENCE,
                "source": {},
            }
        elif isinstance(raw_item, dict):
            item_payload = dict(raw_item)
        else:
            warnings.append(f"Skipped non-object trend item at index {index}.")
            continue
        item_payload["raw"] = raw_item
        try:
            item = AiPublicTrendItem(**item_payload)
        except Exception as exc:
            warnings.append(f"Skipped invalid trend item at index {index}: {exc}")
            continue

        item.platform = (item.platform or "other").lower().strip()
        if item.platform not in SUPPORTED_PLATFORMS:
            item.platform = platforms[0] if len(platforms) == 1 else "other"
        if platform_set and item.platform not in platform_set and item.platform != "news":
            warnings.append(f"Platform mismatch kept for inspection: {item.platform}")
            if len(platforms) == 1:
                item.platform = platforms[0]
        if country_code and item.country and item.country.upper() != country_code.upper():
            warnings.append(f"Country mismatch kept for inspection: {item.country}")
        item.country = item.country or country_code
        item.confidence = max(0.0, min(1.0, float(item.confidence or 0)))
        item.hot_score = max(0.0, min(100.0, float(item.hot_score or 0)))
        if item.hot_score <= 0 and item.rank:
            item.hot_score = round(max(1.0, 101.0 - float(item.rank)), 2)
        discovery_method = _item_discovery_method(raw_item)
        if discovery_method == "public_web_backfill" and not allow_public_web_backfill:
            warnings.append(f"Skipped public web backfill because no topic filter was selected: {item.title or index}")
            continue
        if not item.source.url and fallback_source_url:
            item.source.url = fallback_source_url
            item.source.name = item.source.name or fallback_source_name
            item.source.publisher = item.source.publisher or fallback_source_name
        if not item.source.url:
            warnings.append(f"Trend missing source URL kept for inspection: {item.title or index}")
        elif not _is_allowed_source(item.platform, item.source.url):
            warnings.append(
                f"Disallowed source kept for inspection for {item.platform}: {item.source.url}"
            )
        if item.platform == "facebook" and not _item_has_facebook_signal(item):
            warnings.append(f"Skipped non-Facebook public-web item: {item.title or index}")
            continue
        if require_platform_ranking_source and not _source_matches_platform_ranking(item):
            warnings.append(
                f"Skipped non-ranking source for {item.platform} comprehensive ranking: {item.title or index}"
            )
            continue
        if not item.title.strip():
            item.title = item.summary.strip() or f"{item.platform or 'trend'} trend {index + 1}"
            warnings.append(f"Filled missing title for inspection at index {index}.")
        if discovery_method == "public_web_backfill":
            reason = str(raw_item.get("backfill_reason") or "ranking filter returned insufficient matching items").strip()
            warnings.append(f"Backfilled {item.platform} trend from public web: {item.title or index}. Reason: {reason}")
        items.append(item)
    return items, warnings


def _item_needs_repair(item: AiPublicTrendItem) -> bool:
    raw_ad_elements = item.raw.get("ad_material_elements") if isinstance(item.raw, dict) else None
    has_ad_elements = isinstance(raw_ad_elements, dict) and any(str(value or "").strip() for value in raw_ad_elements.values())
    required_text = (
        item.title,
        item.summary,
        item.source.url,
        item.source.evidence,
    )
    return (
        any(not str(value or "").strip() for value in required_text)
        or float(item.confidence or 0) < AiPublicTrendsConfig.MIN_CONFIDENCE
        or not has_ad_elements
    )


def _should_repair_items(items: list[AiPublicTrendItem], expected_limit: int) -> bool:
    if not AiPublicTrendsConfig.REPAIR_INCOMPLETE_ITEMS:
        return not items
    if not items:
        return True
    if len(items) < expected_limit:
        return True
    return any(_item_needs_repair(item) for item in items)


def _expanded_platform_limit(limit: int) -> int:
    return max(1, limit)


def _initial_public_candidate_limit(top_n: int, topic: HotTopic | None) -> int:
    return max(1, top_n * 3 if topic is not None else top_n)


def _normalized_host(url: str) -> str:
    host = urlparse(url.strip()).netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    return host


def _is_allowed_source(platform: str, url: str) -> bool:
    if not url.strip():
        return False
    host = _normalized_host(url)
    allowed_hosts = ALLOWED_SOURCE_HOSTS.get(platform, ())
    if not allowed_hosts:
        return False
    return any(host == candidate or host.endswith(f".{candidate}") for candidate in allowed_hosts)


def _item_discovery_method(raw_item: Any) -> str:
    if not isinstance(raw_item, dict):
        return ""
    return str(raw_item.get("discovery_method") or "").strip().lower()


def _item_has_facebook_signal(item: AiPublicTrendItem) -> bool:
    signal_text = " ".join(
        str(part or "")
        for part in (
            item.title,
            item.summary,
            item.source.name,
            item.source.publisher,
            item.source.url,
            item.source.evidence,
        )
    ).lower()
    markers = (
        "facebook",
        "viral on facebook",
        "shared on facebook",
        "facebook users",
        "facebook page",
        "facebook post",
        "facebook discussion",
        "facebook group",
        "on fb",
    )
    return any(marker in signal_text for marker in markers)


def _source_matches_platform_ranking(item: AiPublicTrendItem) -> bool:
    platform = (item.platform or "").lower().strip()
    source_text = " ".join(
        str(part or "")
        for part in (
            item.source.name,
            item.source.publisher,
            item.source.type,
            item.source.url,
        )
    ).lower()
    if _is_allowed_source(platform, item.source.url):
        return True
    if platform == "facebook":
        return "facebook.com" in source_text
    return False


def _allowed_grounding_sources(platform: str, sources: list[dict[str, str]]) -> list[dict[str, str]]:
    return [
        source for source in sources
        if _is_allowed_source(platform, source.get("url", ""))
    ]


def _repair_grounded_platform_items(
    *,
    gemini: Any,
    country_code: str,
    country_name: str,
    market: str,
    platform: str,
    days: int,
    limit: int,
    topic: HotTopic | None,
    raw_payload: list[Any],
    raw_text: str,
    source_candidates: list[dict[str, str]],
    allow_public_web_backfill: bool,
    require_platform_ranking_source: bool,
) -> tuple[list[AiPublicTrendItem], list[str], str, list[Any], list[dict[str, str]]]:
    repair_prompt = _build_repair_prompt(
        country_code=country_code,
        country_name=country_name,
        market=market,
        platform=platform,
        days=days,
        limit=limit,
        source_candidates=source_candidates,
        raw_payload=raw_payload,
        raw_text=raw_text,
        topic=topic,
    )
    repair_text, repair_sources = gemini.grounded_search(
        repair_prompt,
        temperature=0.2,
        max_output_tokens=AiPublicTrendsConfig.MAX_OUTPUT_TOKENS,
        response_mime_type=None,
    )
    repair_payload = _extract_json_array(repair_text)
    repair_items, repair_warnings = _validate_items(
        repair_payload,
        country_code=country_code,
        platforms=(platform,),
        grounding_sources=repair_sources,
        allow_public_web_backfill=allow_public_web_backfill,
        require_platform_ranking_source=require_platform_ranking_source,
    )
    return repair_items, repair_warnings, repair_text, repair_payload, repair_sources


def fetch_ai_public_trends_records(
    market: str = "ph",
    country: str | None = None,
    platforms: str | Iterable[str] | None = None,
    topic: str | None = None,
    days: int | None = None,
    limit: int = 10,
    client: Any | None = None,
) -> dict[str, Any]:
    if not AiPublicTrendsConfig.ENABLED:
        raise RuntimeError("Public trend ranking workflow is disabled.")

    strategy = get_market_strategy(market)
    market_key = strategy.aliases[0]
    get_market_profile(market_key)
    default_country_code, country_name = COUNTRY_BY_MARKET[market_key]
    country_code = (country or default_country_code).upper()
    requested_platforms = _split_platforms(platforms)
    google_category_id = google_trends_category_id_from_topic(topic)
    resolved_topic = None if google_category_id else normalize_hot_topic(topic)
    resolved_days = max(1, days or AiPublicTrendsConfig.DEFAULT_LOOKBACK_DAYS)
    top_n = max(1, limit)
    gemini = client
    logger.info(
        "Fetching public trends. market=%s country=%s platforms=%s topic=%s days=%s limit=%s",
        market_key,
        country_code,
        ",".join(requested_platforms),
        resolved_topic.key if resolved_topic else None,
        resolved_days,
        top_n,
    )
    per_platform_limit = max(1, (top_n + max(1, len(requested_platforms)) - 1) // max(1, len(requested_platforms)))
    initial_query_limit = _initial_public_candidate_limit(per_platform_limit, resolved_topic)
    items: list[AiPublicTrendItem] = []
    warnings: list[str] = []
    all_grounding_sources: list[dict[str, str]] = []
    platform_outputs: dict[str, dict[str, Any]] = {}

    for platform in requested_platforms:
        if platform not in {"google", "x", "facebook"}:
            warning = f"Skipped unsupported public trends platform: {platform}"
            warnings.append(warning)
            platform_outputs[platform] = {
                "prompt_platform": platform,
                "raw_text": "",
                "raw_payload": [],
                "grounding_sources": [],
                "repair_raw_text": "",
                "repair_raw_payload": [],
                "repair_grounding_sources": [],
                "usable_items_count": 0,
                "warnings": [warning],
            }
            continue
        platform_items: list[AiPublicTrendItem] = []
        platform_warnings: list[str] = []
        platform_output: dict[str, Any] | None = None
        for index, multiplier in enumerate((1, *PUBLIC_TRENDS_REFILL_MULTIPLIERS)):
            query_limit = initial_query_limit if index == 0 else max(initial_query_limit + 1, per_platform_limit * multiplier)
            try:
                if platform == "x":
                    platform_items, platform_warnings, platform_output = _fetch_twitter_trending_items(
                        country_code=country_code,
                        market=market_key,
                        topic=resolved_topic,
                        days=resolved_days,
                        limit=query_limit,
                    )
                elif platform == "google":
                    platform_items, platform_warnings, platform_output = _fetch_google_trends_items(
                        country_code=country_code,
                        market=market_key,
                        topic=resolved_topic,
                        days=resolved_days,
                        limit=query_limit,
                        category_id=google_category_id,
                    )
                elif platform == "facebook":
                    if gemini is None:
                        gemini = GeminiClient(model_name=AiPublicTrendsConfig.MODEL)
                    platform_items, platform_warnings, platform_output = _fetch_facebook_public_web_items(
                        gemini=gemini,
                        country_code=country_code,
                        country_name=country_name,
                        market=market_key,
                        topic=resolved_topic,
                        days=resolved_days,
                        limit=query_limit,
                    )
                else:
                    if gemini is None:
                        gemini = GeminiClient(model_name=AiPublicTrendsConfig.MODEL)
                    allow_public_web_backfill = _platform_allows_public_web_backfill(platform, resolved_topic)
                    platform_output = {
                        "prompt_platform": platform,
                        "raw_text": "",
                        "raw_payload": [],
                        "grounding_sources": [],
                        "repair_raw_text": "",
                        "repair_raw_payload": [],
                        "repair_grounding_sources": [],
                        "usable_items_count": 0,
                        "warnings": [],
                    }
                    prompt = _build_prompt(
                        country_code=country_code,
                        country_name=country_name,
                        market=market_key,
                        platform=platform,
                        days=resolved_days,
                        limit=query_limit,
                        topic=resolved_topic,
                    )
                    text, grounding_sources = gemini.grounded_search(
                        prompt,
                        temperature=0.2,
                        max_output_tokens=AiPublicTrendsConfig.MAX_OUTPUT_TOKENS,
                        response_mime_type=None,
                    )
                    try:
                        payload = _extract_json_array(text)
                    except ValueError as exc:
                        payload = []
                        platform_warnings.append(f"{platform} parse retry scheduled: {exc}")
                    platform_items, platform_warnings = _validate_items(
                        payload,
                        country_code=country_code,
                        platforms=(platform,),
                        grounding_sources=grounding_sources,
                        allow_public_web_backfill=allow_public_web_backfill,
                        require_platform_ranking_source=False,
                    )
                    platform_output.update(
                        {
                            "raw_text": text,
                            "raw_payload": payload,
                            "grounding_sources": grounding_sources,
                            "usable_items_count": len(platform_items),
                            "warnings": platform_warnings,
                        }
                    )
                    if platform == "facebook" and not platform_items:
                        repair_items, repair_warnings, repair_text, repair_payload, repair_sources = _repair_grounded_platform_items(
                            gemini=gemini,
                            country_code=country_code,
                            country_name=country_name,
                            market=market_key,
                            platform=platform,
                            days=resolved_days,
                            limit=query_limit,
                            topic=resolved_topic,
                            raw_payload=payload,
                            raw_text=text,
                            source_candidates=grounding_sources,
                            allow_public_web_backfill=allow_public_web_backfill,
                            require_platform_ranking_source=False,
                        )
                        if repair_items:
                            platform_items = repair_items
                        platform_warnings.extend(repair_warnings)
                        platform_output.update(
                            {
                                "repair_raw_text": repair_text,
                                "repair_raw_payload": repair_payload,
                                "repair_grounding_sources": repair_sources,
                                "usable_items_count": len(platform_items),
                                "warnings": platform_warnings,
                            }
                        )
                if len(platform_items) >= per_platform_limit:
                    break
            except Exception as exc:
                warning = f"{platform} public trends fetch failed: {exc}"
                platform_warnings = [warning]
                platform_output = {
                    "prompt_platform": platform,
                    "raw_text": "",
                    "raw_payload": [],
                    "grounding_sources": [],
                    "repair_raw_text": "",
                    "repair_raw_payload": [],
                    "repair_grounding_sources": [],
                    "usable_items_count": 0,
                    "warnings": [warning],
                }
                break
        if platform_output is not None:
            platform_outputs[platform] = platform_output
            all_grounding_sources.extend(platform_output.get("grounding_sources") or [])
        items.extend(platform_items)
        warnings.extend(platform_warnings)

    records = normalize_ai_public_trends(items, market=market_key, limit=max(top_n, len(items)), topic=topic)
    records = deduplicate_story_records(records, limit=top_n)
    return {
        "item_count": len(records),
        "records": records,
        "warnings": warnings,
        "grounding_sources": all_grounding_sources,
        "platform_outputs": platform_outputs,
    }
