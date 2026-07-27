from __future__ import annotations

from typing import Any

from core.domain.hotdata import HotdataWarning
from core.workflows.hotdata_preparation import prepare_records_for_fast_fetch
from core.workflows.platform_fetchers.base import FetcherCapability, PlatformFetchResult, resolve_request_days
from core.workflows.tiktok_creative_center_categories import TIKTOK_CREATIVE_CENTER_CATEGORY_TOPIC_PREFIX
from sources.tiktok.creative_center import fetch_tiktok_creative_center_records


class TikTokHotdataFetcher:
    platform = "tiktok"
    capability = FetcherCapability(
        supports_country=False,
        supports_topic=True,
        supports_days=True,
        supports_grounding=False,
        min_days=7,
    )

    def resolve_topic(self, topic: str | None) -> str | None:
        text = str(topic or "").strip()
        if not text:
            return None
        return text if text.startswith(TIKTOK_CREATIVE_CENTER_CATEGORY_TOPIC_PREFIX) else None

    def fetch(self, request: Any, *, limit: int, topic: str | None) -> PlatformFetchResult:
        result = fetch_tiktok_creative_center_records(
            market=request.market,
            limit=limit,
            topic=topic,
            days=resolve_request_days(request, self.platform, self.capability.min_days),
        )
        records = prepare_records_for_fast_fetch(result["records"])
        return PlatformFetchResult(
            platform=self.platform,
            records=records,
            warnings=[
                HotdataWarning(stage="fetch", platform=self.platform, message=str(warning))
                for warning in result.get("warnings", [])
            ],
            platform_outputs=result.get("platform_outputs", {}),
            social_count=len(records),
        )
