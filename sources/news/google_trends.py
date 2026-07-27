from __future__ import annotations

import html
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from typing import Any
from urllib.parse import quote, urlencode

from config.settings import HotNewsConfig
from core.browser.playwright_client import run_with_playwright_page


SUPPORTED_UI_HOURS = (4, 24, 48, 168)


@dataclass
class GoogleTrendNewsItem:
    title: str
    url: str
    source: str
    snippet: str = ""
    picture: str = ""


@dataclass
class GoogleTrendItem:
    title: str
    url: str
    published_at: datetime | None
    approx_traffic: str = ""
    picture: str = ""
    picture_source: str = ""
    news_items: list[GoogleTrendNewsItem] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def content(self) -> str:
        news_titles = " ".join(item.title for item in self.news_items[:3])
        return " ".join(part for part in (self.title, news_titles) if part).strip()


class _GoogleTrendsTableParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.in_row = False
        self.in_cell = False
        self.rows: list[tuple[list[str], list[str]]] = []
        self._row_cells: list[str] = []
        self._row_terms: list[str] = []
        self._cell_text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attrs_map = dict(attrs)
        if tag == "tr":
            self.in_row = True
            self._row_cells = []
            self._row_terms = []
        elif self.in_row and tag in {"td", "th"}:
            self.in_cell = True
            self._cell_text = []
        if self.in_row and attrs_map.get("data-term"):
            self._row_terms.append(_clean_text(attrs_map["data-term"]))

    def handle_data(self, data: str) -> None:
        if self.in_cell:
            text = _clean_text(data)
            if text:
                self._cell_text.append(text)

    def handle_endtag(self, tag: str) -> None:
        if self.in_row and self.in_cell and tag in {"td", "th"}:
            self._row_cells.append("|".join(self._cell_text))
            self.in_cell = False
            self._cell_text = []
        elif self.in_row and tag == "tr":
            self.rows.append((self._row_cells, self._row_terms))
            self.in_row = False


def _clean_text(value: str | None) -> str:
    return " ".join(html.unescape(value or "").split())


def _dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        key = value.casefold()
        if value and key not in seen:
            seen.add(key)
            result.append(value)
    return result


def _title_from_cell(value: str) -> str:
    parts = [part for part in value.split("|") if part]
    if not parts:
        return ""
    return parts[0]


def _traffic_from_cell(value: str) -> str:
    parts = [part for part in value.split("|") if part]
    for part in parts:
        normalized = part.replace("次搜索", "").replace("searches", "").strip()
        if re.fullmatch(r"\d[\d,.]*\s*(?:[KM]|万)?\+", normalized, flags=re.IGNORECASE):
            return normalized
    return ""


def _relative_started_at(value: str, *, now: datetime) -> datetime | None:
    text = _clean_text(value).lower()
    if not text:
        return None
    first = text.split("|", 1)[0].strip()
    if first in {"yesterday", "昨天"}:
        return now - timedelta(days=1)
    if "前天" in first:
        return now - timedelta(days=2)
    match = re.search(r"(\d+)\s*(minutes?|mins?|m)\s*ago", first)
    if match:
        return now - timedelta(minutes=int(match.group(1)))
    match = re.search(r"(\d+)\s*(hours?|hrs?|h)\s*ago", first)
    if match:
        return now - timedelta(hours=int(match.group(1)))
    match = re.search(r"(\d+)\s*(days?|d)\s*ago", first)
    if match:
        return now - timedelta(days=int(match.group(1)))
    match = re.search(r"(\d+)\s*分钟前", first)
    if match:
        return now - timedelta(minutes=int(match.group(1)))
    match = re.search(r"(\d+)\s*(?:小时|h)前", first)
    if match:
        return now - timedelta(hours=int(match.group(1)))
    match = re.search(r"(\d+)\s*天前", first)
    if match:
        return now - timedelta(days=int(match.group(1)))
    return None


def google_trends_hours_for_days(days: int) -> int:
    requested_hours = max(1, days) * 24
    for hours in SUPPORTED_UI_HOURS:
        if requested_hours <= hours:
            return hours
    return SUPPORTED_UI_HOURS[-1]


def google_trends_days_warning(days: int) -> str | None:
    if max(1, days) * 24 > SUPPORTED_UI_HOURS[-1]:
        return "Google Trends UI supports a maximum lookback of 7 days; Google source used 168 hours."
    return None


class GoogleTrendsUiClient:
    def __init__(
        self,
        base_url: str | None = None,
        timeout_seconds: int | None = None,
        browser_channel: str | None = None,
    ) -> None:
        self.base_url = base_url or "https://trends.google.com/trending"
        self.timeout_seconds = timeout_seconds or HotNewsConfig.REQUEST_TIMEOUT_SECONDS
        self.browser_channel = browser_channel if browser_channel is not None else HotNewsConfig.GOOGLE_TRENDS_BROWSER_CHANNEL

    def build_url(self, geo: str, *, hours: int, category: str | None = None) -> str:
        query_params = {"geo": geo.upper(), "hours": hours, "sort": "search-volume", "hl": "en-US"}
        category_value = str(category or "").strip()
        if category_value:
            query_params["category"] = category_value
        query = urlencode(query_params)
        return f"{self.base_url}?{query}"

    def fetch(self, geo: str, *, hours: int, limit: int, category: str | None = None) -> list[GoogleTrendItem]:
        url = self.build_url(geo, hours=hours, category=category)
        payload = self._render_page(url)
        return parse_google_trends_ui(payload, geo=geo, hours=hours, limit=limit, category=category)

    def _render_page(self, url: str) -> str:
        timeout_ms = max(25, self.timeout_seconds) * 1000

        def _capture(page: Any) -> str:
            page.wait_for_selector("tr", timeout=timeout_ms)
            deadline = time.monotonic() + (timeout_ms / 1000)
            payload = ""
            while time.monotonic() < deadline:
                body_text = page.locator("body").inner_text(timeout=5000)
                payload = page.content()
                if re.search(r"\d[\d,.]*\s*(?:K|M|万)?\+", body_text, flags=re.IGNORECASE):
                    break
                page.wait_for_timeout(500)
            return payload

        payload = run_with_playwright_page(
            url=url,
            timeout_seconds=self.timeout_seconds,
            action=_capture,
            browser_channel=self.browser_channel,
            timeout_error_prefix="Google Trends UI fetch timed out",
            runtime_error_prefix="Google Trends UI fetch failed via Playwright",
        )
        if not payload:
            raise RuntimeError("Google Trends UI returned an empty page.")
        return payload


def parse_google_trends_ui(
    payload: str,
    *,
    geo: str,
    hours: int,
    limit: int,
    category: str | None = None,
) -> list[GoogleTrendItem]:
    parser = _GoogleTrendsTableParser()
    parser.feed(payload)
    now = datetime.now(timezone.utc)
    items: list[GoogleTrendItem] = []
    for cells, related_terms in parser.rows:
        if len(cells) < 4:
            continue
        title = _title_from_cell(cells[1])
        traffic = _traffic_from_cell(cells[2]) or _traffic_from_cell(cells[1])
        if not title or not traffic:
            continue
        breakdown_terms = _dedupe(related_terms)
        started_at = _relative_started_at(cells[3], now=now)
        explore_url = "https://trends.google.com/trends/explore?" + urlencode(
            {"q": title, "date": f"now {max(1, min(7, hours // 24))}-d", "geo": geo.upper(), "hl": "en-US"}
        )
        news_items = [
            GoogleTrendNewsItem(
                title=term,
                url=f"https://www.google.com/search?q={quote(term)}",
                source="Google Trends related query",
            )
            for term in breakdown_terms[:5]
        ]
        items.append(
            GoogleTrendItem(
                title=title,
                url=explore_url,
                published_at=started_at,
                approx_traffic=traffic,
                news_items=news_items,
                raw={
                    "source": "google_trends_ui",
                    "geo": geo.upper(),
                    "hours": hours,
                    "category": str(category or "").strip(),
                    "search_volume": traffic,
                    "started_at_label": cells[3],
                    "related_queries": breakdown_terms,
                },
            )
        )
        if len(items) >= max(1, limit):
            break
    return items
