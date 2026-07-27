from __future__ import annotations

from dataclasses import dataclass
from typing import Final


GOOGLE_TRENDS_CATEGORY_TOPIC_PREFIX: Final = "google_category:"


@dataclass(frozen=True)
class GoogleTrendsCategory:
    id: str
    label_cn: str
    lens_en: str
    search_terms_en: str
    social_ranking_question: str


GOOGLE_TRENDS_CATEGORIES: Final = (
    GoogleTrendsCategory("8", "爱好与休闲", "hobbies, leisure activities, crafts, outdoor recreation, lifestyle interests, communities", "hobby leisure craft outdoor recreation lifestyle community trending", "What hobby, leisure, craft, outdoor recreation, or lifestyle interest topics are people discussing most right now?"),
    GoogleTrendsCategory("13", "宠物与动物", "pets, animals, pet care, animal stories, wildlife, pet products", "pet animal pet care wildlife pet product viral story trending", "What pet, animal, pet-care, wildlife, or animal story topics are attracting attention right now?"),
    GoogleTrendsCategory("10", "法律与政府", "law, government services, regulation, public policy, civic issues, legal news", "law government service regulation public policy civic legal news trending", "What law, government service, regulation, public policy, or civic issue topics are being discussed right now?"),
    GoogleTrendsCategory("16", "购物", "shopping, retail, ecommerce, deals, malls, consumer products, sales events", "shopping retail ecommerce deal mall consumer product sale trending", "What shopping, retail, ecommerce, deal, mall, or consumer product topics are trending right now?"),
    GoogleTrendsCategory("18", "技术", "technology, AI, apps, smartphones, internet platforms, telecom, gadgets, software", "technology AI app smartphone internet platform telecom gadget software trending", "What technology, AI, app, smartphone, platform, telecom, gadget, or software topics are getting unusual attention right now?"),
    GoogleTrendsCategory("7", "健康", "health, healthcare, wellness, medicine, fitness, public health, mental health", "health healthcare wellness medicine fitness public health mental health trending", "What health, healthcare, wellness, medicine, fitness, or public health topics are people discussing right now?"),
    GoogleTrendsCategory("15", "科学", "science, space, discoveries, research, environment science, education, innovation", "science space discovery research environment education innovation trending", "What science, space, discovery, research, environment, or innovation topics are attracting attention right now?"),
    GoogleTrendsCategory("19", "旅行与交通", "travel, transportation, flights, commuting, public transit, tourism, road conditions", "travel transportation flight commute public transit tourism road traffic trending", "What travel, transportation, flight, commute, transit, tourism, or road condition topics are trending right now?"),
    GoogleTrendsCategory("2", "美容与时尚", "beauty, fashion, skincare, makeup, style trends, salons, influencers", "beauty fashion skincare makeup style salon influencer trending", "What beauty, fashion, skincare, makeup, style, salon, or influencer topics are trending right now?"),
    GoogleTrendsCategory("11", "其他", "general viral topics, unusual stories, mixed public discussion, cross-category trends", "viral unusual story public discussion mixed trend local trending", "What general viral, unusual, cross-category, or mixed public discussion topics are spreading right now?"),
    GoogleTrendsCategory("20", "气候", "weather, climate, storms, heat, rain, flooding, environmental conditions", "weather climate storm heat rain flood environmental condition trending", "What weather, climate, storm, heat, rain, flood, or environmental condition topics are affecting people right now?"),
    GoogleTrendsCategory("1", "汽车与交通工具", "cars, motorcycles, vehicles, auto market, driving, traffic, mobility", "car motorcycle vehicle auto market driving traffic mobility trending", "What car, motorcycle, vehicle, auto market, driving, traffic, or mobility topics are trending right now?"),
    GoogleTrendsCategory("3", "商业与金融", "business, finance, banking, fintech, loans, credit, prices, economy, jobs", "business finance banking fintech loan credit price economy job trending", "What business, finance, banking, fintech, credit, loan, price, economy, or job topics are being discussed right now?"),
    GoogleTrendsCategory("17", "体育", "sports, teams, matches, athletes, leagues, tournaments, fan moments", "sports team match athlete league tournament fan moment trending", "What sports topics, matches, athletes, teams, leagues, tournaments, or fan moments are driving discussion right now?"),
    GoogleTrendsCategory("5", "饮食", "food, restaurants, cooking, groceries, drinks, dining, food prices", "food restaurant cooking grocery drink dining food price trending", "What food, restaurant, cooking, grocery, drink, dining, or food-price topics are trending right now?"),
    GoogleTrendsCategory("6", "游戏", "gaming, esports, mobile games, streamers, releases, game communities", "gaming esports mobile game streamer release game community trending", "What gaming, esports, mobile game, streamer, release, or game community topics are trending right now?"),
    GoogleTrendsCategory("4", "娱乐", "entertainment, celebrities, music, movies, TV, concerts, creators, viral culture", "entertainment celebrity music movie TV concert creator viral culture trending", "What entertainment, celebrity, creator, music, movie, concert, or viral culture topics are people discussing most right now?"),
    GoogleTrendsCategory("14", "政治", "politics, elections, politicians, parties, public affairs, government controversy", "politics election politician party public affairs government controversy trending", "What politics, election, politician, party, public affairs, or government controversy topics are being discussed right now?"),
    GoogleTrendsCategory("9", "职业与教育", "jobs, careers, education, schools, universities, exams, workplace, skills", "job career education school university exam workplace skill trending", "What job, career, education, school, university, exam, workplace, or skill topics are affecting people right now?"),
)

_CATEGORY_BY_ID: Final = {item.id: item for item in GOOGLE_TRENDS_CATEGORIES}


def google_trends_category_topic(category_id: str) -> str:
    return f"{GOOGLE_TRENDS_CATEGORY_TOPIC_PREFIX}{str(category_id).strip()}"


def google_trends_category_id_from_topic(topic: str | None) -> str | None:
    text = str(topic or "").strip()
    if not text.startswith(GOOGLE_TRENDS_CATEGORY_TOPIC_PREFIX):
        return None
    category_id = text.removeprefix(GOOGLE_TRENDS_CATEGORY_TOPIC_PREFIX).strip()
    return category_id if category_id in _CATEGORY_BY_ID else None


def google_trends_category_label(category_id: str | None) -> str | None:
    if not category_id:
        return None
    item = _CATEGORY_BY_ID.get(str(category_id).strip())
    return item.label_cn if item else None


def google_trends_category_from_topic(topic: str | None) -> GoogleTrendsCategory | None:
    category_id = google_trends_category_id_from_topic(topic)
    if not category_id:
        return None
    return _CATEGORY_BY_ID.get(category_id)
