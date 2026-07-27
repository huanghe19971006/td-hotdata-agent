from __future__ import annotations

import html
import re
from datetime import datetime
from email.utils import parsedate_to_datetime
from typing import Callable
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from xml.etree import ElementTree

from config.market_profiles import MARKET_PROFILES
from config.settings import HotNewsConfig

from .models import NewsArticle


FetchText = Callable[[str, int], str]

DEFAULT_CATEGORY_QUERIES_BY_MARKET: dict[str, dict[str, tuple[str, ...]]] = {
    key: value["news"]["category_queries"]
    for key, value in MARKET_PROFILES.items()
}
DEFAULT_PH_CATEGORY_QUERIES = DEFAULT_CATEGORY_QUERIES_BY_MARKET["ph"]


def _default_fetch_text(url: str, timeout_seconds: int) -> str:
    request = Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0 Safari/537.36"
            )
        },
    )
    with urlopen(request, timeout=timeout_seconds) as response:
        charset = response.headers.get_content_charset() or "utf-8"
        return response.read().decode(charset, errors="replace")


def _strip_html(value: str) -> str:
    text = html.unescape(value or "")
    text = re.sub(r"<[^>]+>", " ", text)
    return " ".join(text.split())


def _parse_pub_date(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    return parsed


def _clean_title(title: str, source_name: str) -> str:
    cleaned = _strip_html(title)
    if source_name:
        suffix = f" - {source_name}"
        if cleaned.endswith(suffix):
            cleaned = cleaned[: -len(suffix)].strip()
    return cleaned


def parse_google_news_rss(payload: str, category: str, query: str) -> list[NewsArticle]:
    root = ElementTree.fromstring(payload)
    articles: list[NewsArticle] = []

    for item in root.findall("./channel/item"):
        source = item.find("source")
        source_name = _strip_html(source.text if source is not None and source.text else "")
        source_url = source.attrib.get("url", "") if source is not None else ""

        raw_title = item.findtext("title") or ""
        title = _clean_title(raw_title, source_name)
        url = (item.findtext("link") or "").strip()
        summary = _strip_html(item.findtext("description") or "")
        published_at = _parse_pub_date(item.findtext("pubDate"))

        if not title or not url:
            continue

        articles.append(
            NewsArticle(
                category=category,
                query=query,
                title=title,
                url=url,
                source_name=source_name or "Google News",
                published_at=published_at,
                summary=summary,
                raw={
                    "guid": item.findtext("guid") or "",
                    "source_url": source_url,
                    "raw_title": raw_title,
                },
            )
        )

    return articles


class GoogleNewsRssClient:
    def __init__(
        self,
        base_url: str | None = None,
        fetch_text: FetchText | None = None,
        timeout_seconds: int | None = None,
    ) -> None:
        self.base_url = base_url or HotNewsConfig.GOOGLE_NEWS_BASE_URL
        self.fetch_text = fetch_text or _default_fetch_text
        self.timeout_seconds = timeout_seconds or HotNewsConfig.REQUEST_TIMEOUT_SECONDS

    def build_url(
        self,
        query: str,
        lookback_days: int,
        *,
        locale: str | None = None,
        region: str | None = None,
        ceid: str | None = None,
    ) -> str:
        search_query = f"{query} when:{lookback_days}d"
        params = {
            "q": search_query,
            "hl": locale or HotNewsConfig.GOOGLE_NEWS_LOCALE,
            "gl": region or HotNewsConfig.GOOGLE_NEWS_REGION,
            "ceid": ceid or HotNewsConfig.GOOGLE_NEWS_CEID,
        }
        return f"{self.base_url}?{urlencode(params)}"

    def fetch(
        self,
        category_queries: dict[str, tuple[str, ...]] | None = None,
        lookback_days: int | None = None,
        *,
        locale: str | None = None,
        region: str | None = None,
        ceid: str | None = None,
    ) -> list[NewsArticle]:
        queries = category_queries or DEFAULT_PH_CATEGORY_QUERIES
        days = lookback_days or HotNewsConfig.DEFAULT_LOOKBACK_DAYS
        articles: list[NewsArticle] = []

        for category, query_list in queries.items():
            for query in query_list:
                url = self.build_url(query, days, locale=locale, region=region, ceid=ceid)
                payload = self.fetch_text(url, self.timeout_seconds)
                articles.extend(parse_google_news_rss(payload, category, query))

        return articles
