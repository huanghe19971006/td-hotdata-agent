from __future__ import annotations

from typing import Any

from core.domain.hotdata import HotdataWarning
from core.workflows.fetch_ai_public_trends import fetch_ai_public_trends_records
from core.workflows.hotdata_preparation import prepare_records_for_fast_fetch
from core.workflows.platform_fetchers.base import FetcherCapability, PlatformFetchResult, resolve_request_days
from core.workflows.tiktok_creative_center_categories import TIKTOK_CREATIVE_CENTER_CATEGORY_TOPIC_PREFIX


class AiPublicHotdataFetcher:
    def __init__(self, platform: str):
        self.platform = platform
        self.capability = FetcherCapability(
            supports_country=True,
            supports_topic=True,
            supports_days=True,
            supports_grounding=platform in {"x", "facebook"},
            min_days=1,
        )

    def resolve_topic(self, topic: str | None) -> str | None:
        text = str(topic or "").strip()
        if not text or text.startswith(TIKTOK_CREATIVE_CENTER_CATEGORY_TOPIC_PREFIX):
            return None
        return text

    def fetch(self, request: Any, *, limit: int, topic: str | None) -> PlatformFetchResult:
        result = fetch_ai_public_trends_records(
            market=request.market,
            country=request.country,
            platforms=[self.platform],
            topic=topic,
            days=resolve_request_days(request, self.platform, self.capability.min_days),
            limit=limit,
        )
        return PlatformFetchResult(
            platform=self.platform,
            records=prepare_records_for_fast_fetch(result["records"]),
            warnings=[
                HotdataWarning(stage="fetch", platform=self.platform, message=str(warning))
                for warning in result.get("warnings", [])
            ],
            platform_outputs=result.get("platform_outputs", {}),
            social_count=0,
        )
