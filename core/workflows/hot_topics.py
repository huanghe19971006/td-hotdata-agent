from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class HotTopic:
    key: str
    label_cn: str
    lens_en: str
    search_terms_en: str
    social_ranking_question: str


HOT_TOPICS: dict[str, HotTopic] = {
    "entertainment": HotTopic(
        key="entertainment",
        label_cn="娱乐",
        lens_en="entertainment, celebrity, music, movies, TV, concerts, creators, viral culture",
        search_terms_en="entertainment celebrity music movie TV concert creator viral culture",
        social_ranking_question="What entertainment, celebrity, creator, music, movie, concert, or viral culture topics are people discussing most right now?",
    ),
    "sports": HotTopic(
        key="sports",
        label_cn="体育",
        lens_en="sports, teams, matches, athletes, leagues, tournaments, fan moments",
        search_terms_en="sports teams matches athletes leagues tournament fan trending",
        social_ranking_question="What sports topics, matches, athletes, teams, leagues, tournaments, or fan moments are driving discussion right now?",
    ),
    "social_news": HotTopic(
        key="social_news",
        label_cn="社会新闻",
        lens_en="social news, breaking stories, public safety, community issues, viral local stories",
        search_terms_en="breaking social news public safety community issue viral local story",
        social_ranking_question="What social news, breaking stories, public safety, community issue, or viral local stories are spreading right now?",
    ),
    "holiday": HotTopic(
        key="holiday",
        label_cn="节日",
        lens_en="holidays, festivals, seasonal events, celebrations, shopping seasons, travel moments",
        search_terms_en="holiday festival seasonal event celebration shopping season travel trending",
        social_ranking_question="What holiday, festival, celebration, seasonal event, shopping season, or travel topics are attracting attention right now?",
    ),
    "policy": HotTopic(
        key="policy",
        label_cn="政策",
        lens_en="government policy, regulation, elections, public affairs, transport, education, economy",
        search_terms_en="government policy regulation election public affairs transport education economy trending",
        social_ranking_question="What government policy, regulation, public affairs, election, transport, education, or economic policy topics are being discussed right now?",
    ),
    "consumption": HotTopic(
        key="consumption",
        label_cn="消费",
        lens_en="consumer spending, prices, shopping, retail, food, fuel, transport, cost of living",
        search_terms_en="consumer spending prices shopping retail food fuel transport cost of living trending",
        social_ranking_question="What consumer spending, prices, shopping, food, fuel, transport, or cost-of-living topics are trending right now?",
    ),
    "finance": HotTopic(
        key="finance",
        label_cn="金融",
        lens_en="finance, banking, fintech, mobile wallet, loans, credit, interest rates, inflation, currency",
        search_terms_en="finance banking fintech mobile wallet loan credit interest rate inflation currency trending",
        social_ranking_question="What finance, banking, fintech, mobile wallet, credit, loan, inflation, currency, or interest-rate topics are being discussed right now?",
    ),
    "technology": HotTopic(
        key="technology",
        label_cn="科技",
        lens_en="technology, AI, apps, smartphones, internet platforms, telecom, gadgets, software",
        search_terms_en="technology AI app smartphone internet platform telecom gadget software trending",
        social_ranking_question="What technology, AI, app, smartphone, internet platform, telecom, gadget, or software topics are getting unusual attention right now?",
    ),
    "livelihood": HotTopic(
        key="livelihood",
        label_cn="民生",
        lens_en="livelihood, daily life, transport, education, utilities, jobs, housing, healthcare, household budgets",
        search_terms_en="livelihood daily life transport education utilities jobs housing healthcare household budget trending",
        social_ranking_question="What livelihood, daily life, transport, education, utilities, jobs, housing, healthcare, or household-budget topics are affecting people right now?",
    ),
}


def normalize_hot_topic(topic: str | None) -> HotTopic | None:
    normalized = (topic or "").strip().lower().replace("-", "_")
    if not normalized:
        return None
    if normalized in {"social", "society", "social-news", "society_news"}:
        normalized = "social_news"
    if normalized in {"tech"}:
        normalized = "technology"
    if normalized in {"living", "daily_life", "people_livelihood", "民生"}:
        normalized = "livelihood"
    return HOT_TOPICS.get(normalized)


def hot_topic_label(topic: str | None) -> str | None:
    resolved = normalize_hot_topic(topic)
    return resolved.label_cn if resolved else None
