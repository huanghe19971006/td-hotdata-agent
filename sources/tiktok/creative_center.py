from __future__ import annotations

import re
import time
from math import log10
from typing import Any

from config.settings import HotNewsConfig
from core.analysis.market_strategies import get_market_strategy
from core.browser.playwright_client import run_with_playwright_page
from core.processing.unified_record import build_unified_record
from core.workflows.tiktok_creative_center_categories import (
    tiktok_creative_center_category_from_label,
    tiktok_creative_center_category_from_topic,
)


TIKTOK_CREATIVE_CENTER_URL = "https://ads.tiktok.com/creative/creativeCenter/trends/hashtag"
TIKTOK_CREATIVE_CENTER_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)
TIKTOK_CREATIVE_CENTER_COUNTRY_BY_MARKET = {
    "id": "Indonesia",
    "mx": "Mexico",
    "ph": "Philippines",
    "th": "Thailand",
}

def _lookback_label(days: int) -> str:
    if max(1, int(days)) <= 7:
        return "Last 7 days"
    if max(1, int(days)) <= 30:
        return "Last 30 days"
    return "Last 90 days"


def _metric_to_number(value: str) -> float:
    text = str(value or "").strip().upper().replace(",", "")
    if not text:
        return 0.0
    multiplier = 1.0
    if text.endswith("K"):
        multiplier = 1_000.0
        text = text[:-1]
    elif text.endswith("M"):
        multiplier = 1_000_000.0
        text = text[:-1]
    elif text.endswith("B"):
        multiplier = 1_000_000_000.0
        text = text[:-1]
    try:
        return float(text) * multiplier
    except ValueError:
        return 0.0


def _tiktok_hot_score(*, posts: str, views: str) -> float:
    posts_value = _metric_to_number(posts)
    views_value = _metric_to_number(views)
    view_score = min(78.0, log10(max(views_value, 1.0)) * 8.5)
    post_score = min(22.0, log10(max(posts_value, 1.0)) * 4.0)
    return round(min(100.0, max(1.0, view_score + post_score)), 2)


def _normalize_hashtag(value: str) -> str:
    text = str(value or "").strip()
    return text if text.startswith("#") else f"#{text}" if text else ""


def _country_name_for_market(market: str) -> str:
    market_key = get_market_strategy(market).aliases[0]
    country_name = TIKTOK_CREATIVE_CENTER_COUNTRY_BY_MARKET.get(market_key)
    if country_name:
        return country_name
    supported = ", ".join(sorted(code.upper() for code in TIKTOK_CREATIVE_CENTER_COUNTRY_BY_MARKET))
    raise ValueError(
        "TikTok Creative Center public hashtag trends currently support only "
        f"{supported}; unsupported market: {market_key.upper()}."
    )


def _extract_rows(page: Any) -> list[dict[str, Any]]:
    return page.locator(".grid.w-full.cursor-pointer[data-index]").evaluate_all(
        """
        (rows) => rows.map((row) => {
          const lines = (row.innerText || "")
            .split("\\n")
            .map((item) => item.trim())
            .filter(Boolean);
          const postsIndex = lines.indexOf("Posts");
          const viewsIndex = lines.indexOf("Views");
          return {
            rank: lines[0] || "",
            hashtag: lines[1] || "",
            categories: postsIndex > 2 ? lines.slice(2, postsIndex - 1) : [],
            posts: postsIndex > 0 ? lines[postsIndex - 1] || "" : "",
            views: viewsIndex > 0 ? lines[viewsIndex - 1] || "" : "",
          };
        })
        """
    )


def _wait_for_rows(page: Any, *, timeout_ms: int) -> list[dict[str, Any]]:
    deadline = time.monotonic() + timeout_ms / 1000
    rows: list[dict[str, Any]] = []
    while time.monotonic() < deadline:
        rows = _extract_rows(page)
        if rows and rows[0].get("hashtag"):
            return rows
        page.wait_for_timeout(500)
    raise RuntimeError("TikTok Creative Center returned no visible hashtag rows.")


def _open_select(locator: Any, page: Any, *, timeout_ms: int) -> None:
    locator.click(timeout=timeout_ms)
    page.wait_for_timeout(300)


def _select_option(page: Any, locator: Any, label: str, *, timeout_ms: int) -> None:
    _open_select(locator, page, timeout_ms=timeout_ms)
    option = page.locator(".byted-select-option", has_text=label).last
    option.click(timeout=timeout_ms)
    page.wait_for_timeout(1200)


def fetch_tiktok_creative_center_records(
    *,
    market: str,
    topic: str | None,
    days: int,
    limit: int,
) -> dict[str, Any]:
    country_name = _country_name_for_market(market)
    lookback_label = _lookback_label(days)
    selected_category = tiktok_creative_center_category_from_topic(topic)
    if selected_category is None:
        selected_category = tiktok_creative_center_category_from_label("All")

    timeout_seconds = max(30, HotNewsConfig.REQUEST_TIMEOUT_SECONDS)
    timeout_ms = timeout_seconds * 1000

    def _capture(page: Any) -> dict[str, Any]:
        page.wait_for_timeout(4000)
        page.locator("text=See analytics").first.wait_for(timeout=timeout_ms)
        _select_option(page, page.locator(".trends-header-country-select"), country_name, timeout_ms=timeout_ms)
        if selected_category and selected_category.label_en != "All":
            _select_option(page, page.locator(".cc-select").nth(0), selected_category.label_en, timeout_ms=timeout_ms)
        _select_option(page, page.locator(".cc-select").nth(1), lookback_label, timeout_ms=timeout_ms)
        rows = _wait_for_rows(page, timeout_ms=timeout_ms)
        return {
            "page_url": page.url,
            "country_name": country_name,
            "lookback_label": lookback_label,
            "rows": rows,
        }

    payload = run_with_playwright_page(
        url=TIKTOK_CREATIVE_CENTER_URL,
        timeout_seconds=timeout_seconds,
        action=_capture,
        user_agent=TIKTOK_CREATIVE_CENTER_USER_AGENT,
        timeout_error_prefix="TikTok Creative Center fetch timed out",
        runtime_error_prefix="TikTok Creative Center fetch failed via Playwright",
    )

    market_key = get_market_strategy(market).aliases[0]
    max_items = min(max(1, limit), 3)
    records: list[dict[str, Any]] = []
    for raw in payload["rows"][:max_items]:
        hashtag = _normalize_hashtag(raw.get("hashtag"))
        if not hashtag:
            continue
        rank_text = str(raw.get("rank") or "").strip()
        rank = int(rank_text) if rank_text.isdigit() else len(records) + 1
        categories_en = tuple(str(item).strip() for item in raw.get("categories") or [] if str(item).strip())
        categories_cn = tuple(
            resolved.label_cn if resolved else item
            for item in categories_en
            for resolved in [tiktok_creative_center_category_from_label(item)]
        )
        posts = str(raw.get("posts") or "").strip()
        views = str(raw.get("views") or "").strip()
        posts_value = _metric_to_number(posts)
        views_value = _metric_to_number(views)
        hot_score = _tiktok_hot_score(posts=posts, views=views)
        selected_category_label_cn = selected_category.label_cn if selected_category else "全部"
        summary = (
            f"{payload['country_name']} TikTok 热门话题 {hashtag}，"
            f"时间范围 {payload['lookback_label']}，帖子量 {posts}，播放量 {views}。"
        )
        if categories_cn:
            summary = f"{summary} 站内标签：{' / '.join(categories_cn)}。"
        record = build_unified_record(
            rank=rank,
            market=market_key,
            source_type="social",
            platform="social",
            source_platform="tiktok",
            post_id=f"tiktok-creative-center:{market_key}:{selected_category.key}:{lookback_label}:{re.sub(r'[^a-z0-9]+', '-', hashtag.lower()).strip('-')}",
            url=payload["page_url"],
            source_url=payload["page_url"],
            date_posted=None,
            source_name="TikTok Creative Center",
            title=hashtag,
            summary=summary,
            source_content="\n".join(
                part
                for part in [
                    hashtag,
                    " / ".join(categories_en),
                    f"Posts: {posts}",
                    f"Views: {views}",
                ]
                if part
            ),
            category=selected_category_label_cn,
            hot_score=hot_score,
            hashtags=[hashtag],
            source_metadata={
                "site": "tiktok_creative_center",
                "country_name_en": payload["country_name"],
                "lookback_label_en": payload["lookback_label"],
                "selected_category_en": selected_category.label_en,
                "selected_category_cn": selected_category.label_cn,
                "row_categories_en": list(categories_en),
                "row_categories_cn": list(categories_cn),
                "posts": posts,
                "views": views,
                "posts_value": posts_value,
                "views_value": views_value,
                "login_mode": "public",
                "public_result_cap": 3,
            },
        )
        records.append(record)
    warnings = ["TikTok Creative Center public page is used in unauthenticated mode, so at most 3 hashtag rows are available per request."]
    return {
        "records": records,
        "warnings": warnings,
        "platform_outputs": {
            "tiktok": {
                "site": "tiktok_creative_center",
                "country_name_en": payload["country_name"],
                "lookback_label_en": payload["lookback_label"],
                "selected_category_en": selected_category.label_en,
                "selected_category_cn": selected_category.label_cn,
                "public_result_cap": 3,
            }
        },
    }
