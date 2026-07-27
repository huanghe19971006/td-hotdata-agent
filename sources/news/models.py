from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass
class NewsArticle:
    category: str
    query: str
    title: str
    url: str
    source_name: str
    published_at: datetime | None = None
    summary: str = ""
    raw: dict[str, Any] = field(default_factory=dict)
    hot_score: float = 0.0

    @property
    def content(self) -> str:
        parts = [self.title, self.summary]
        return " ".join(part.strip() for part in parts if part and part.strip())
