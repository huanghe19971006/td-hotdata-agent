from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

from core.domain.hotdata import HotdataWarning


@dataclass
class FetcherCapability:
    supports_country: bool = True
    supports_topic: bool = True
    supports_days: bool = True
    supports_grounding: bool = False
    min_days: int = 1


@dataclass
class PlatformFetchResult:
    platform: str
    records: list[dict[str, Any]]
    warnings: list[HotdataWarning] = field(default_factory=list)
    platform_outputs: dict[str, dict[str, Any]] = field(default_factory=dict)
    social_count: int = 0


class HotdataFetcher(Protocol):
    platform: str
    capability: FetcherCapability

    def resolve_topic(self, topic: str | None) -> str | None:
        ...

    def fetch(self, request: Any, *, limit: int, topic: str | None) -> PlatformFetchResult:
        ...


def resolve_request_days(request: Any, platform: str, default_days: int) -> int:
    days_by_platform = getattr(request, "days_by_platform", None)
    if isinstance(days_by_platform, dict) and platform in days_by_platform:
        value = days_by_platform[platform]
    else:
        value = getattr(request, "days", default_days)
    try:
        return max(1, int(value))
    except (TypeError, ValueError):
        return max(1, int(default_days))
