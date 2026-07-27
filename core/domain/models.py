from dataclasses import dataclass, field
from typing import Any


@dataclass
class RawHotPost:
    platform: str
    raw: dict[str, Any]


@dataclass
class HotItem:
    platform: str
    post_id: str
    url: str
    content: str
    date_posted: str | None = None
    hashtags: list[str] = field(default_factory=list)
    metrics: dict[str, int] = field(default_factory=dict)


@dataclass
class AdElements:
    market: str
    values: dict[str, Any]


@dataclass
class CreativePrompt:
    asset_type: str
    prompt: str
    negative_prompt: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class GeneratedAsset:
    asset_type: str
    provider: str
    uri: str
    metadata: dict[str, Any] = field(default_factory=dict)
