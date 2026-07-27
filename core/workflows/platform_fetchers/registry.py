from __future__ import annotations

from typing import Any

from core.workflows.platform_fetchers.ai_public import AiPublicHotdataFetcher
from core.workflows.platform_fetchers.base import HotdataFetcher, PlatformFetchResult
from core.workflows.platform_fetchers.tiktok import TikTokHotdataFetcher


FETCHERS: dict[str, HotdataFetcher] = {
    "google": AiPublicHotdataFetcher("google"),
    "x": AiPublicHotdataFetcher("x"),
    "facebook": AiPublicHotdataFetcher("facebook"),
    "tiktok": TikTokHotdataFetcher(),
}
SUPPORTED_HOTDATA_PLATFORMS = frozenset(FETCHERS)


def normalize_hotdata_platforms(platforms: list[str] | None) -> list[str]:
    aliases = {
        "twitter": "x",
        "twitter/x": "x",
        "google_trends": "google",
        "tiktok": "tiktok",
    }
    normalized = [
        aliases.get(str(platform).strip().lower(), str(platform).strip().lower())
        for platform in (platforms or [])
        if str(platform).strip()
    ]
    values = list(dict.fromkeys(normalized))
    unsupported = [platform for platform in values if platform not in SUPPORTED_HOTDATA_PLATFORMS]
    if unsupported:
        raise ValueError(f"Unsupported hotdata platform(s): {', '.join(unsupported)}")
    if not values:
        raise ValueError("Please select at least one hotdata platform.")
    return values


def fetch_hotdata_platform(request: Any, platform: str, *, limit: int) -> PlatformFetchResult:
    fetcher = FETCHERS.get(platform)
    if not fetcher:
        raise ValueError(f"Unsupported hotdata platform: {platform}")
    return fetcher.fetch(request, limit=limit, topic=fetcher.resolve_topic(request.topic))
