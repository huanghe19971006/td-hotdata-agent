from __future__ import annotations

from dataclasses import dataclass
from typing import Final


TIKTOK_CREATIVE_CENTER_CATEGORY_TOPIC_PREFIX: Final = "tiktok_category:"


@dataclass(frozen=True)
class TikTokCreativeCenterCategory:
    key: str
    label_en: str
    label_cn: str


TIKTOK_CREATIVE_CENTER_CATEGORIES: Final = (
    TikTokCreativeCenterCategory("all", "All", "全部"),
    TikTokCreativeCenterCategory("education", "Education", "教育"),
    TikTokCreativeCenterCategory("vehicle_transportation", "Vehicle & Transportation", "汽车与交通"),
    TikTokCreativeCenterCategory("baby_kids_maternity", "Baby, Kids & Maternity", "母婴与儿童"),
    TikTokCreativeCenterCategory("beauty_personal_care", "Beauty & Personal Care", "美妆与个护"),
    TikTokCreativeCenterCategory("tech_electronics", "Tech & Electronics", "科技与电子"),
    TikTokCreativeCenterCategory("travel", "Travel", "旅游"),
    TikTokCreativeCenterCategory("household_products", "Household Products", "家居日用"),
    TikTokCreativeCenterCategory("pets", "Pets", "宠物"),
    TikTokCreativeCenterCategory("home_improvement", "Home Improvement", "家装家居"),
    TikTokCreativeCenterCategory("apparel_accessories", "Apparel & Accessories", "服饰与配饰"),
    TikTokCreativeCenterCategory("news_entertainment", "News & Entertainment", "新闻与娱乐"),
    TikTokCreativeCenterCategory("games", "Games", "游戏"),
    TikTokCreativeCenterCategory("food_beverage", "Food & Beverage", "食品与饮料"),
    TikTokCreativeCenterCategory("sports_outdoor", "Sports & Outdoor", "运动与户外"),
    TikTokCreativeCenterCategory("health", "Health", "健康"),
)

_CATEGORY_BY_KEY: Final = {item.key: item for item in TIKTOK_CREATIVE_CENTER_CATEGORIES}
_CATEGORY_BY_LABEL_EN: Final = {item.label_en.casefold(): item for item in TIKTOK_CREATIVE_CENTER_CATEGORIES}


def tiktok_creative_center_category_topic(category_key: str) -> str:
    return f"{TIKTOK_CREATIVE_CENTER_CATEGORY_TOPIC_PREFIX}{str(category_key).strip()}"


def tiktok_creative_center_category_key_from_topic(topic: str | None) -> str | None:
    text = str(topic or "").strip()
    if not text.startswith(TIKTOK_CREATIVE_CENTER_CATEGORY_TOPIC_PREFIX):
        return None
    category_key = text.removeprefix(TIKTOK_CREATIVE_CENTER_CATEGORY_TOPIC_PREFIX).strip()
    return category_key if category_key in _CATEGORY_BY_KEY else None


def tiktok_creative_center_category_from_topic(topic: str | None) -> TikTokCreativeCenterCategory | None:
    category_key = tiktok_creative_center_category_key_from_topic(topic)
    if not category_key:
        return None
    return _CATEGORY_BY_KEY.get(category_key)


def tiktok_creative_center_category_from_label(label_en: str | None) -> TikTokCreativeCenterCategory | None:
    text = str(label_en or "").strip()
    if not text:
        return None
    return _CATEGORY_BY_LABEL_EN.get(text.casefold())
