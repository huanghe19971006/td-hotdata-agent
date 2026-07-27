from __future__ import annotations

from typing import Final


CONTENT_TYPE_OPTIONS: Final = (
    "新闻与娱乐",
    "职业与教育",
    "汽车与交通",
    "母婴与儿童",
    "美容与个护",
    "技术",
    "旅行与交通",
    "家居生活",
    "宠物与动物",
    "购物",
    "商业与金融",
    "健康",
    "科学",
    "体育",
    "饮食",
    "游戏",
    "政治与政务",
    "法律与政府",
    "气候",
    "生活方式",
    "其他",
)

_ALIASES: Final = {
    "全部": "其他",
    "社会新闻": "新闻与娱乐",
    "娱乐": "新闻与娱乐",
    "新闻娱乐": "新闻与娱乐",
    "News & Entertainment": "新闻与娱乐",
    "教育": "职业与教育",
    "Education": "职业与教育",
    "职业教育": "职业与教育",
    "汽车与交通工具": "汽车与交通",
    "Vehicle & Transportation": "汽车与交通",
    "母婴儿童": "母婴与儿童",
    "Baby, Kids & Maternity": "母婴与儿童",
    "美容与时尚": "美容与个护",
    "美妆与个护": "美容与个护",
    "Beauty & Personal Care": "美容与个护",
    "科技与电子": "技术",
    "Tech & Electronics": "技术",
    "旅游": "旅行与交通",
    "Travel": "旅行与交通",
    "家居日用": "家居生活",
    "家装家居": "家居生活",
    "Household Products": "家居生活",
    "Home Improvement": "家居生活",
    "宠物": "宠物与动物",
    "Pets": "宠物与动物",
    "服饰与配饰": "购物",
    "Apparel & Accessories": "购物",
    "金融": "商业与金融",
    "Business & Finance": "商业与金融",
    "Health": "健康",
    "Science": "科学",
    "Sports": "体育",
    "Sports & Outdoor": "体育",
    "Food & Beverage": "饮食",
    "Food": "饮食",
    "Games": "游戏",
    "Gaming": "游戏",
    "Politics": "政治与政务",
    "Government": "政治与政务",
    "Law & Government": "法律与政府",
    "Climate": "气候",
    "Lifestyle": "生活方式",
    "政策": "政治与政务",
    "政治": "政治与政务",
    "爱好与休闲": "生活方式",
}

_OPTION_SET: Final = set(CONTENT_TYPE_OPTIONS)
_ALIAS_BY_CASEFOLD: Final = {key.casefold(): value for key, value in _ALIASES.items()}


def normalize_content_type(value: str | None, *, default: str = "其他") -> str:
    text = str(value or "").strip()
    if not text:
        return default
    if text in _OPTION_SET:
        return text
    return _ALIAS_BY_CASEFOLD.get(text.casefold(), default)


def content_type_filter_values(value: str | None) -> tuple[str, ...]:
    normalized = normalize_content_type(value, default="")
    if not normalized:
        return ()
    values = [normalized]
    values.extend(alias for alias, target in _ALIASES.items() if target == normalized)
    return tuple(dict.fromkeys(values))
