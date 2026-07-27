from __future__ import annotations

import hashlib
import logging
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

from config.market_profiles import get_market_profile
from config.settings import HotNewsConfig
from core.analysis.market_strategies import get_market_strategy
from core.analysis.schema import normalize_ad_elements
from core.processing.record_labels import annotate_record_labels
from core.processing.story_dedup import deduplicate_story_records
from core.processing.unified_record import build_unified_record
from sources.news.google_news import GoogleNewsRssClient
from sources.news.models import NewsArticle

logger = logging.getLogger(__name__)

HOT_NEWS_REFILL_MULTIPLIERS = (5, 10, 20, 30)

CATEGORY_WEIGHTS: dict[str, float] = {
    "finance": 24.0,
    "consumption": 20.0,
    "technology": 17.0,
    "entertainment": 14.0,
}

CREDIT_RELEVANCE_KEYWORDS: dict[str, float] = {
    "loan": 15.0,
    "credit": 14.0,
    "lending": 13.0,
    "fintech": 12.0,
    "gcash": 12.0,
    "maya": 12.0,
    "bsp": 11.0,
    "inflation": 11.0,
    "peso": 10.0,
    "interest": 10.0,
    "fuel": 9.0,
    "tuition": 9.0,
    "salary": 8.0,
    "payday": 8.0,
    "shopping": 7.0,
    "lazada": 7.0,
    "shopee": 7.0,
    "smartphone": 7.0,
    "telco": 6.0,
    "concert": 5.0,
    "festival": 5.0,
}

MARKET_CREDIT_RELEVANCE_KEYWORDS: dict[str, dict[str, float]] = {
    "ph": CREDIT_RELEVANCE_KEYWORDS,
    "mx": {
        "prestamo": 15.0,
        "credito": 14.0,
        "fintech": 12.0,
        "banxico": 11.0,
        "inflacion": 11.0,
        "peso": 10.0,
        "gasolina": 9.0,
        "colegiatura": 9.0,
        "quincena": 8.0,
        "oxxo": 7.0,
        "coppel": 7.0,
        "spei": 7.0,
        "smartphone": 6.0,
        "concierto": 5.0,
    },
    "pk": {
        "loan": 15.0,
        "credit": 14.0,
        "fintech": 12.0,
        "sbp": 11.0,
        "inflation": 11.0,
        "mehngai": 11.0,
        "rupee": 10.0,
        "petrol": 9.0,
        "electricity": 9.0,
        "bill": 9.0,
        "school fee": 9.0,
        "salary": 8.0,
        "easypaisa": 7.0,
        "jazzcash": 7.0,
        "psl": 5.0,
    },
    "th": {
        "loan": 15.0,
        "credit": 14.0,
        "fintech": 12.0,
        "inflation": 11.0,
        "baht": 10.0,
        "debt": 10.0,
        "promptpay": 9.0,
        "fuel": 9.0,
        "school": 8.0,
        "ค่าครองชีพ": 11.0,
        "ค่าไฟ": 9.0,
        "เงินเดือน": 8.0,
        "ผ่อน": 8.0,
        "มือถือ": 6.0,
        "คอนเสิร์ต": 5.0,
    },
    "id": {
        "pinjaman": 15.0,
        "kredit": 14.0,
        "pinjol": 13.0,
        "fintech": 12.0,
        "inflasi": 11.0,
        "rupiah": 10.0,
        "bbm": 9.0,
        "bensin": 9.0,
        "sembako": 9.0,
        "tagihan": 9.0,
        "gaji": 8.0,
        "ovo": 7.0,
        "dana": 7.0,
        "gopay": 7.0,
        "konser": 5.0,
    },
}

SCENARIO_PROFILES: tuple[dict[str, object], ...] = (
    {
        "terms": ("fuel", "gasoline", "diesel", "transport", "commute"),
        "hot_keyword": "Fuel Price / Pamasahe",
        "context": "Transport and fuel-cost pressure for Filipino commuters",
        "emotion": "Budget anxiety",
        "target_group": "Commuters, riders, employees, delivery workers",
        "demand_type": "Daily Expense Bridge Loan",
        "pain_point": "Pamasahe and fuel costs squeeze cash before payday",
        "hot_time_window": "Next 72 hours and payday week",
        "language_tone": "Practical Taglish, empathetic and direct",
        "convert_incentive": "Fast application, clear fees, flexible repayment",
        "content_form": "Mobile-first commuter scene graphic",
        "user_budget_level": "Small 1k-5k PHP",
        "spread_motivation": "Everyday commute empathy and budget relief",
    },
    {
        "terms": ("tuition", "school", "classes", "student", "education"),
        "hot_keyword": "Tuition Fee / Back-to-school",
        "context": "Opening of classes and education payment pressure",
        "emotion": "Parent and student anxiety",
        "target_group": "Parents, college students, working students",
        "demand_type": "Education Loan",
        "pain_point": "Cannot pay tuition, supplies, and transport in one go",
        "hot_time_window": "June school opening season",
        "language_tone": "Warm Taglish reassurance",
        "convert_incentive": "Flexible installment, transparent cost, fast review",
        "content_form": "Family or student life-scene post",
        "user_budget_level": "Medium 5k-50k PHP",
        "spread_motivation": "Education and family responsibility empathy",
    },
    {
        "terms": ("inflation", "price", "prices", "peso", "interest", "bsp", "rate"),
        "hot_keyword": "Inflation / Presyo",
        "context": "Household budgets affected by prices, peso, and rate news",
        "emotion": "Cautious budgeting",
        "target_group": "Salary workers, families, micro-entrepreneurs",
        "demand_type": "Emergency Cash Loan",
        "pain_point": "Daily expenses rise faster than available cash",
        "hot_time_window": "News cycle plus next salary cutoff",
        "language_tone": "Trust-building Taglish with clear-cost framing",
        "convert_incentive": "Transparent fees, no collateral, quick review",
        "content_form": "Bills and grocery-budget explainer graphic",
        "user_budget_level": "Small-Medium 1k-30k PHP",
        "spread_motivation": "Shared cost-of-living pressure",
    },
    {
        "terms": ("gcash", "maya", "e-wallet", "wallet", "app", "digital bank", "fintech"),
        "hot_keyword": "GCash / Maya / Digital Finance",
        "context": "Mobile-first finance and wallet adoption in the Philippines",
        "emotion": "Convenience-seeking but trust cautious",
        "target_group": "Mobile wallet users, freelancers, online sellers",
        "demand_type": "Mobile Cash Loan",
        "pain_point": "Needs quick cash without branch visits or long paperwork",
        "hot_time_window": "Immediate app-driven conversion window",
        "language_tone": "Modern, simple Taglish, app-native",
        "convert_incentive": "Fast mobile application, clear eligibility, secure process",
        "content_form": "Phone UI plus real-life expense scene",
        "user_budget_level": "Small-Medium 1k-30k PHP",
        "spread_motivation": "Convenience and speed for mobile-first users",
    },
    {
        "terms": ("lazada", "shopee", "sale", "shopping", "consumer", "gadget"),
        "hot_keyword": "Online Shopping / Installment",
        "context": "E-commerce, gadgets, and household purchase moments",
        "emotion": "Excited but price-sensitive",
        "target_group": "Young office workers, online shoppers, families",
        "demand_type": "Consumption Installment",
        "pain_point": "Wants to buy needed items but short on cash today",
        "hot_time_window": "Sale days and payday-adjacent shopping windows",
        "language_tone": "Promotional Taglish with no overpromising",
        "convert_incentive": "Flexible repayment, clear total cost, fast application",
        "content_form": "Deal-list or gadget-shopping graphic",
        "user_budget_level": "Small-Medium 1k-30k PHP",
        "spread_motivation": "Discount and practical purchase sharing",
    },
    {
        "terms": ("concert", "festival", "movie", "music", "p-pop", "celebrity", "showbiz"),
        "hot_keyword": "Entertainment Spend / Barkada Plans",
        "context": "Entertainment events and fan moments driving discretionary spending",
        "emotion": "FOMO and excitement",
        "target_group": "Young workers, students, fans, barkada groups",
        "demand_type": "Lifestyle Consumption Loan",
        "pain_point": "Event, travel, food, and ticket costs arrive before payday",
        "hot_time_window": "Event announcement and ticket-sale window",
        "language_tone": "Fun Taglish, careful not to imply guaranteed approval",
        "convert_incentive": "Small flexible amount, fast app flow, transparent repayment",
        "content_form": "Barkada event-planning short video or graphic",
        "user_budget_level": "Small 1k-10k PHP",
        "spread_motivation": "Shared excitement and FOMO",
    },
    {
        "terms": ("ai", "smartphone", "telco", "globe", "smart", "startup", "technology"),
        "hot_keyword": "Tech / Smartphone Upgrade",
        "context": "Digital lifestyle, telco, AI, and phone-upgrade conversation",
        "emotion": "Aspirational practicality",
        "target_group": "Mobile-first workers, creators, students, freelancers",
        "demand_type": "Gadget Installment",
        "pain_point": "Needs a better phone or data setup for work and daily life",
        "hot_time_window": "Launch week and payday gadget-shopping window",
        "language_tone": "Modern Taglish, benefit-led and trustworthy",
        "convert_incentive": "Flexible monthly repayment and clear fees",
        "content_form": "Phone-centric creator or work-from-phone scene",
        "user_budget_level": "Medium 5k-50k PHP",
        "spread_motivation": "Upgrade aspiration with practical work utility",
    },
)

DEFAULT_PROFILE: dict[str, str] = {
    "hot_keyword": "Philippines Trending News",
    "context": "Recent Philippines news with advertising relevance",
    "emotion": "Timely awareness",
    "target_group": "Filipino mobile-first consumers",
    "demand_type": "General Cash Loan",
    "pain_point": "Short-term cash gap around a current life event",
    "hot_time_window": "Next 72 hours",
    "language_tone": "Empathetic Taglish, practical and compliant",
    "convert_incentive": "Fast application, transparent fees, flexible repayment",
    "content_form": "Social-native life-scene graphic",
    "user_budget_level": "Small-Medium 1k-30k PHP",
    "spread_motivation": "Timely local relevance",
}

MARKET_NEWS_PROFILES: dict[str, tuple[dict[str, object], ...]] = {
    "mx": (
        {
            "terms": ("gasolina", "transporte", "camion", "metro", "movilidad"),
            "hot_keyword": "Gasolina / Transporte",
            "context": "Transport and fuel-cost pressure for Mexican commuters and workers",
            "emotion": "Budget anxiety",
            "target_group": "Commuters, workers, delivery riders, families",
            "demand_type": "Prestamo para Gastos Diarios",
            "pain_point": "Transport and fuel costs consume cash before quincena",
            "hot_time_window": "Next 72 hours and quincena week",
            "language_tone": "Practical Spanish with clear-cost reassurance",
            "convert_incentive": "Fast review, clear fees, flexible repayment",
            "content_form": "Commuter or household-budget social graphic",
            "user_budget_level": "Small-Medium 1k-20k MXN",
            "spread_motivation": "Everyday commute empathy and budget relief",
        },
        {
            "terms": ("colegiatura", "escuela", "utiles", "estudiante", "educacion"),
            "hot_keyword": "Colegiatura / Gasto Escolar",
            "context": "School and education payment pressure in Mexico",
            "emotion": "Parent and student anxiety",
            "target_group": "Parents, students, working students",
            "demand_type": "Prestamo Educativo",
            "pain_point": "School fees and supplies stack up at the same time",
            "hot_time_window": "Back-to-school and payment windows",
            "language_tone": "Warm, family-first Spanish",
            "convert_incentive": "Flexible installments and transparent cost",
            "content_form": "Family or student life-scene creative",
            "user_budget_level": "Medium 5k-30k MXN",
            "spread_motivation": "Education and family responsibility empathy",
        },
        {
            "terms": ("inflacion", "precio", "precios", "banxico", "peso", "despensa"),
            "hot_keyword": "Inflacion / Costo de Vida",
            "context": "Household budgets affected by inflation and rising prices in Mexico",
            "emotion": "Cautious budgeting",
            "target_group": "Salary workers, families, micro-business owners",
            "demand_type": "Prestamo de Emergencia",
            "pain_point": "Daily expenses rise faster than available cash",
            "hot_time_window": "News cycle and quincena cutoff",
            "language_tone": "Trust-building Spanish with cost clarity",
            "convert_incentive": "Transparent fees, quick review, flexible repayment",
            "content_form": "Bills and grocery-budget explainer creative",
            "user_budget_level": "Small-Medium 1k-20k MXN",
            "spread_motivation": "Shared cost-of-living pressure",
        },
        {
            "terms": ("fintech", "wallet", "app", "spei", "credito", "prestamo", "oxxo"),
            "hot_keyword": "Fintech / Credito Digital",
            "context": "Mobile-first finance and digital borrowing conversation in Mexico",
            "emotion": "Convenience-seeking but trust cautious",
            "target_group": "Mobile wallet users, freelancers, online sellers",
            "demand_type": "Credito Digital",
            "pain_point": "Needs quick cash without branch visits or heavy paperwork",
            "hot_time_window": "Immediate app-driven conversion window",
            "language_tone": "Modern, simple Spanish, app-native",
            "convert_incentive": "Fast mobile application, clear eligibility, secure process",
            "content_form": "Phone UI plus real-life expense scene",
            "user_budget_level": "Small-Medium 1k-20k MXN",
            "spread_motivation": "Convenience and speed for mobile-first users",
        },
    ),
    "pk": (
        {
            "terms": ("petrol", "fuel", "transport", "commute", "bill", "electricity"),
            "hot_keyword": "Petrol / Bills Pressure",
            "context": "Fuel, utility, and daily commuting cost pressure in Pakistan",
            "emotion": "Budget anxiety",
            "target_group": "Commuters, workers, delivery riders, families",
            "demand_type": "Daily Expense Bridge Loan",
            "pain_point": "Petrol and bills squeeze cash before salary day",
            "hot_time_window": "Next 72 hours and salary week",
            "language_tone": "Practical Urdu-English mix, direct and supportive",
            "convert_incentive": "Fast application, clear charges, flexible repayment",
            "content_form": "Household-bill or commuter social graphic",
            "user_budget_level": "Small-Medium 10k-250k PKR",
            "spread_motivation": "Everyday expense empathy and budget relief",
        },
        {
            "terms": ("school fee", "school", "student", "education", "tuition"),
            "hot_keyword": "School Fee / Education Spend",
            "context": "School fee and education payment pressure in Pakistan",
            "emotion": "Parent and student anxiety",
            "target_group": "Parents, students, working students",
            "demand_type": "Education Loan",
            "pain_point": "Fees, books, and transport costs hit together",
            "hot_time_window": "School-payment season",
            "language_tone": "Warm and family-first",
            "convert_incentive": "Flexible installments and transparent cost",
            "content_form": "Family or student life-scene creative",
            "user_budget_level": "Medium 20k-250k PKR",
            "spread_motivation": "Education and family responsibility empathy",
        },
        {
            "terms": ("inflation", "mehngai", "rupee", "sbp", "price", "prices"),
            "hot_keyword": "Mehngai / Inflation",
            "context": "Household budgets under inflation and rupee pressure in Pakistan",
            "emotion": "Cautious budgeting",
            "target_group": "Salary workers, families, micro-business owners",
            "demand_type": "Emergency Cash Loan",
            "pain_point": "Everyday expenses rise faster than available cash",
            "hot_time_window": "News cycle and salary cutoff",
            "language_tone": "Trust-building Urdu-English mix with cost clarity",
            "convert_incentive": "Transparent charges, quick review, flexible repayment",
            "content_form": "Bills and grocery-budget explainer creative",
            "user_budget_level": "Small-Medium 10k-250k PKR",
            "spread_motivation": "Shared cost-of-living pressure",
        },
        {
            "terms": ("easypaisa", "jazzcash", "wallet", "app", "fintech", "loan"),
            "hot_keyword": "Wallet / Digital Loan",
            "context": "Mobile-first finance and app-based borrowing conversation in Pakistan",
            "emotion": "Convenience-seeking but trust cautious",
            "target_group": "Mobile wallet users, freelancers, online sellers",
            "demand_type": "Mobile Cash Loan",
            "pain_point": "Needs quick cash without branch visits or paperwork",
            "hot_time_window": "Immediate app-driven conversion window",
            "language_tone": "Simple app-native Urdu-English mix",
            "convert_incentive": "Fast mobile application, secure process, clear charges",
            "content_form": "Phone UI plus real-life expense scene",
            "user_budget_level": "Small-Medium 10k-250k PKR",
            "spread_motivation": "Convenience and speed for mobile-first users",
        },
    ),
    "th": (
        {
            "terms": ("fuel", "transport", "commute", "ค่าไฟ", "bill", "utility"),
            "hot_keyword": "Fuel / Utility Pressure",
            "context": "Transport and household bill pressure in Thailand",
            "emotion": "Budget anxiety",
            "target_group": "Commuters, workers, families",
            "demand_type": "Daily Expense Bridge Loan",
            "pain_point": "Transport and utility costs tighten cash before salary",
            "hot_time_window": "Next 72 hours and salary week",
            "language_tone": "Practical Thai-English mix, direct and supportive",
            "convert_incentive": "Fast application, clear cost, flexible repayment",
            "content_form": "Household-bill or commuter social graphic",
            "user_budget_level": "Small-Medium 3k-80k THB",
            "spread_motivation": "Everyday expense empathy and budget relief",
        },
        {
            "terms": ("school", "student", "education", "ค่าเทอม", "tuition"),
            "hot_keyword": "School / Family Expense",
            "context": "Education and family spending pressure in Thailand",
            "emotion": "Parent and student anxiety",
            "target_group": "Parents, students, working students",
            "demand_type": "Education Loan",
            "pain_point": "Fees, supplies, and transport costs arrive together",
            "hot_time_window": "School-payment season",
            "language_tone": "Warm and family-first",
            "convert_incentive": "Flexible installments and transparent cost",
            "content_form": "Family or student life-scene creative",
            "user_budget_level": "Medium 10k-80k THB",
            "spread_motivation": "Education and family responsibility empathy",
        },
        {
            "terms": ("inflation", "baht", "debt", "ค่าครองชีพ", "price", "prices"),
            "hot_keyword": "Cost of Living / Debt Pressure",
            "context": "Household budgets under inflation and debt pressure in Thailand",
            "emotion": "Cautious budgeting",
            "target_group": "Salary workers, families, small merchants",
            "demand_type": "Emergency Cash Loan",
            "pain_point": "Daily expenses and debt obligations rise faster than cash on hand",
            "hot_time_window": "News cycle and salary cutoff",
            "language_tone": "Trust-building Thai-English mix with cost clarity",
            "convert_incentive": "Transparent costs, quick review, flexible repayment",
            "content_form": "Bills and grocery-budget explainer creative",
            "user_budget_level": "Small-Medium 3k-80k THB",
            "spread_motivation": "Shared cost-of-living pressure",
        },
        {
            "terms": ("promptpay", "wallet", "app", "fintech", "loan", "credit"),
            "hot_keyword": "PromptPay / Digital Finance",
            "context": "Mobile-first finance and digital borrowing conversation in Thailand",
            "emotion": "Convenience-seeking but trust cautious",
            "target_group": "Mobile wallet users, freelancers, online sellers",
            "demand_type": "Mobile Cash Loan",
            "pain_point": "Needs quick cash without branch visits or paperwork",
            "hot_time_window": "Immediate app-driven conversion window",
            "language_tone": "Simple app-native Thai-English blend",
            "convert_incentive": "Fast mobile application, secure process, clear costs",
            "content_form": "Phone UI plus real-life expense scene",
            "user_budget_level": "Small-Medium 3k-80k THB",
            "spread_motivation": "Convenience and speed for mobile-first users",
        },
    ),
    "id": (
        {
            "terms": ("bbm", "bensin", "transport", "commute", "tagihan", "listrik"),
            "hot_keyword": "BBM / Tagihan Harian",
            "context": "Transport, fuel, and bill pressure in Indonesia",
            "emotion": "Budget anxiety",
            "target_group": "Commuters, workers, families, delivery riders",
            "demand_type": "Pinjaman Kebutuhan Harian",
            "pain_point": "Fuel and bill costs squeeze cash before payday",
            "hot_time_window": "Next 72 hours and salary week",
            "language_tone": "Practical Indonesian, direct and supportive",
            "convert_incentive": "Fast application, transparent biaya, flexible cicilan",
            "content_form": "Household-bill or commuter social graphic",
            "user_budget_level": "Small-Medium 500k-15jt IDR",
            "spread_motivation": "Everyday expense empathy and budget relief",
        },
        {
            "terms": ("sekolah", "student", "education", "school", "tuition"),
            "hot_keyword": "Biaya Sekolah / Keluarga",
            "context": "Education and family spending pressure in Indonesia",
            "emotion": "Parent and student anxiety",
            "target_group": "Parents, students, working students",
            "demand_type": "Pinjaman Pendidikan",
            "pain_point": "School fees, supplies, and transport costs arrive together",
            "hot_time_window": "School-payment season",
            "language_tone": "Warm and family-first",
            "convert_incentive": "Flexible cicilan and transparent biaya",
            "content_form": "Family or student life-scene creative",
            "user_budget_level": "Medium 2jt-15jt IDR",
            "spread_motivation": "Education and family responsibility empathy",
        },
        {
            "terms": ("inflasi", "rupiah", "harga", "sembako", "biaya hidup"),
            "hot_keyword": "Inflasi / Biaya Hidup",
            "context": "Household budgets under inflation and living-cost pressure in Indonesia",
            "emotion": "Cautious budgeting",
            "target_group": "Salary workers, families, small merchants",
            "demand_type": "Pinjaman Tunai Darurat",
            "pain_point": "Daily expenses rise faster than available cash",
            "hot_time_window": "News cycle and salary cutoff",
            "language_tone": "Trust-building Indonesian with cost clarity",
            "convert_incentive": "Transparent biaya, quick review, flexible cicilan",
            "content_form": "Bills and grocery-budget explainer creative",
            "user_budget_level": "Small-Medium 500k-15jt IDR",
            "spread_motivation": "Shared cost-of-living pressure",
        },
        {
            "terms": ("pinjol", "ovo", "dana", "gopay", "wallet", "app", "fintech"),
            "hot_keyword": "Pinjol / E-wallet",
            "context": "Mobile-first finance and app-based borrowing conversation in Indonesia",
            "emotion": "Convenience-seeking but trust cautious",
            "target_group": "Mobile wallet users, freelancers, online sellers",
            "demand_type": "Pinjaman Tunai Digital",
            "pain_point": "Needs quick cash without branch visits or paperwork",
            "hot_time_window": "Immediate app-driven conversion window",
            "language_tone": "Simple app-native Indonesian",
            "convert_incentive": "Fast mobile application, secure process, clear biaya",
            "content_form": "Phone UI plus real-life expense scene",
            "user_budget_level": "Small-Medium 500k-15jt IDR",
            "spread_motivation": "Convenience and speed for mobile-first users",
        },
    ),
}


def _split_csv(value: str | Iterable[str] | None) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str):
        raw_items = value.split(",")
    else:
        raw_items = value
    return tuple(item.strip().lower() for item in raw_items if item and item.strip())


def normalize_categories(categories: str | Iterable[str] | None = None) -> tuple[str, ...]:
    requested = _split_csv(categories) or HotNewsConfig.DEFAULT_CATEGORIES
    supported = set(HotNewsConfig.DEFAULT_CATEGORIES)
    unknown = tuple(category for category in requested if category not in supported)
    if unknown:
        raise ValueError(
            "Unsupported hot news categories: "
            f"{', '.join(unknown)}. Supported: {', '.join(sorted(supported))}"
        )
    return tuple(dict.fromkeys(requested))


def build_category_queries(market: str, categories: Iterable[str]) -> dict[str, tuple[str, ...]]:
    news_config = get_market_profile(market)["news"]
    category_queries = news_config["category_queries"]
    return {category: category_queries[category] for category in categories}


def _normalize_title(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (value or "").lower()).strip()


def deduplicate_articles(articles: Iterable[NewsArticle]) -> list[NewsArticle]:
    seen: dict[str, NewsArticle] = {}
    for article in articles:
        key = _normalize_title(article.title) or article.url
        if key not in seen:
            seen[key] = article
            continue
        existing = seen[key]
        if CATEGORY_WEIGHTS.get(article.category, 0) > CATEGORY_WEIGHTS.get(existing.category, 0):
            seen[key] = article
    return list(seen.values())


def _source_priority_score(source_name: str, market: str) -> float:
    source = (source_name or "").lower()
    if not source:
        return 0.0
    priorities = get_market_profile(market)["news"].get("source_priority") or HotNewsConfig.SOURCE_PRIORITY
    for index, priority in enumerate(priorities):
        if priority and priority in source:
            return max(2.0, 10.0 - index * 0.6)
    return 2.0


def _has_fuel_price_context(text: str) -> bool:
    return any(
        term in text
        for term in (
            "fuel price",
            "gasoline",
            "diesel",
            "pump price",
            "rollback",
            "transport",
            "commute",
        )
    )


def _is_excluded_source(article: NewsArticle) -> bool:
    source_name = (article.source_name or "").lower()
    source_url = str(article.raw.get("source_url", "")).lower()
    return any(
        excluded in source_name or excluded in source_url
        for excluded in HotNewsConfig.SOURCE_EXCLUDE
    )


def compute_hot_score(
    article: NewsArticle,
    market: str = "ph",
    now: datetime | None = None,
    lookback_days: int | None = None,
) -> float:
    reference_now = now or datetime.now(timezone.utc)
    days = max(1, lookback_days or HotNewsConfig.DEFAULT_LOOKBACK_DAYS)
    base_score = CATEGORY_WEIGHTS.get(article.category, 10.0)

    recency_score = 6.0
    if article.published_at is not None:
        published_at = article.published_at
        if published_at.tzinfo is None:
            published_at = published_at.replace(tzinfo=timezone.utc)
        age_seconds = max(0.0, (reference_now - published_at).total_seconds())
        recency_score = max(0.0, 36.0 * (1.0 - age_seconds / (days * 24 * 3600)))

    market_key = get_market_strategy(market).aliases[0]
    text = article.content.lower()
    keyword_score = 0.0
    keywords = MARKET_CREDIT_RELEVANCE_KEYWORDS.get(market_key, CREDIT_RELEVANCE_KEYWORDS)
    for keyword, weight in keywords.items():
        if keyword == "fuel" and not _has_fuel_price_context(text):
            continue
        if keyword in text:
            keyword_score += weight
    keyword_score = min(keyword_score, 34.0)

    score = base_score + recency_score + keyword_score + _source_priority_score(article.source_name, market)
    return round(score, 2)


def rank_articles(
    articles: Iterable[NewsArticle],
    market: str,
    limit: int,
    lookback_days: int,
    now: datetime | None = None,
) -> list[NewsArticle]:
    ranked = deduplicate_articles(articles)
    reference_now = now or datetime.now(timezone.utc)
    cutoff = reference_now - timedelta(days=max(1, lookback_days))

    filtered: list[NewsArticle] = []
    for article in ranked:
        if _is_excluded_source(article):
            continue
        if article.published_at is not None:
            published_at = article.published_at
            if published_at.tzinfo is None:
                published_at = published_at.replace(tzinfo=timezone.utc)
            if published_at < cutoff:
                continue
        article.hot_score = compute_hot_score(article, market, reference_now, lookback_days)
        filtered.append(article)

    filtered.sort(
        key=lambda item: (
            item.hot_score,
            item.published_at.timestamp() if item.published_at else 0.0,
        ),
        reverse=True,
    )
    return filtered[: max(1, limit)]


def _profile_for_article(article: NewsArticle, market: str) -> dict[str, str]:
    market_key = get_market_strategy(market).aliases[0]
    if market_key != "ph":
        return _market_specific_profile_for_article(article, market_key)
    text = article.content.lower()
    for profile in SCENARIO_PROFILES:
        terms = profile["terms"]
        if profile.get("hot_keyword") == "Fuel Price / Pamasahe" and not _has_fuel_price_context(text):
            continue
        if isinstance(terms, tuple) and any(term in text for term in terms):
            return {key: str(value) for key, value in profile.items() if key != "terms"}
    default_profile = DEFAULT_PROFILE.copy()
    default_profile["market"] = market_key.upper()
    return default_profile


def _market_specific_profile_for_article(article: NewsArticle, market: str) -> dict[str, str]:
    market_profile = get_market_profile(market)
    country_name = market_profile["country_name_en"]
    text = article.content.lower()
    for profile in MARKET_NEWS_PROFILES.get(market, ()):
        terms = profile["terms"]
        if isinstance(terms, tuple) and any(term in text for term in terms):
            return {key: str(value) for key, value in profile.items() if key != "terms"}
    return {
        "hot_keyword": f"{country_name} Finance Trend",
        "context": f"Recent {country_name} financial and household news with advertising relevance",
        "emotion": "Timely awareness",
        "target_group": f"{country_name} mobile-first consumers",
        "demand_type": "General Cash Loan",
        "pain_point": "Short-term cash gap around a current life event",
        "hot_time_window": "Next 72 hours",
        "language_tone": "Practical, compliant, and locally relevant",
        "convert_incentive": "Fast application, transparent fees, flexible repayment",
        "content_form": "Social-native life-scene graphic",
        "user_budget_level": "Small-Medium local budget",
        "spread_motivation": "Timely local relevance",
    }


def build_ad_material_elements(article: NewsArticle, market: str = "ph") -> dict[str, Any]:
    strategy = get_market_strategy(market)
    market_key = strategy.aliases[0]
    market_profile = get_market_profile(market)
    profile = _profile_for_article(article, market_key)
    source_label = article.source_name or "Google News"
    context = f"{profile['context']} - reference news: {article.title} ({source_label})"
    elements = {
        "market": strategy.code,
        "hot_keyword": profile["hot_keyword"],
        "context": context,
        "emotion": profile["emotion"],
        "target_group": profile["target_group"],
        "demand_type": profile["demand_type"],
        "pain_point": profile["pain_point"],
        "hot_time_window": profile["hot_time_window"],
        "language_tone": profile["language_tone"],
        "convert_incentive": profile["convert_incentive"],
        "content_form": profile["content_form"],
        "user_budget_level": profile["user_budget_level"],
        "taboo_keyword": "100% approved, no checking, free money, guaranteed loan, hidden fee",
        "spread_motivation": profile["spread_motivation"],
    }
    return normalize_ad_elements(elements, market_profile["country_code"])


def _stable_post_id(article: NewsArticle) -> str:
    digest = hashlib.sha1(f"{article.title}|{article.url}".encode("utf-8")).hexdigest()[:12]
    return f"news-{digest}"


def article_to_record(article: NewsArticle, rank: int, market: str) -> dict:
    published = article.published_at.isoformat() if article.published_at else None
    ad_elements = build_ad_material_elements(article, market)
    market_key = get_market_strategy(market).aliases[0]
    source_content = " ".join(
        part
        for part in (
            article.title,
            article.summary,
            f"Category: {article.category}",
            f"Source: {article.source_name}",
        )
        if part
    )
    record = build_unified_record(
        rank=rank,
        market=market_key,
        source_type="news",
        platform="news",
        source_platform="google_news",
        post_id=_stable_post_id(article),
        url=article.url,
        source_url=str(article.raw.get("source_url") or article.url),
        date_posted=published,
        source_name=article.source_name,
        title=article.title,
        summary=article.summary,
        source_content=source_content,
        category=article.category,
        hot_score=article.hot_score,
        hashtags=[article.category],
        ad_material_elements=ad_elements,
        creative_reference_elements={
            "source_name": article.source_name,
            "category": article.category,
            "hook_angle": ad_elements["pain_point"],
            "visual_anchor": ad_elements["content_form"],
            "copy_tone": ad_elements["language_tone"],
        },
        source_metadata={
            "query": article.query,
            "raw": article.raw,
            "publisher": article.source_name,
        },
        extra_fields={
            "news_metadata": {
                "query": article.query,
                "raw": article.raw,
            },
        },
    )
    return annotate_record_labels(record, market)


def default_output_path(market: str, days: int, limit: int) -> Path:
    market_key = get_market_strategy(market).aliases[0]
    return Path(HotNewsConfig.OUTPUT_DIR) / f"{market_key}-hot-news-last{days}d-top{limit}.json"


def fetch_hot_news_records(
    market: str = "ph",
    categories: str | Iterable[str] | None = None,
    lookback_days: int | None = None,
    limit: int | None = None,
    client: GoogleNewsRssClient | None = None,
    now: datetime | None = None,
) -> list[dict]:
    strategy = get_market_strategy(market)
    market_key = strategy.aliases[0]
    market_profile = get_market_profile(market_key)
    news_config = market_profile["news"]

    days = max(1, lookback_days or HotNewsConfig.DEFAULT_LOOKBACK_DAYS)
    top_n = max(1, limit or HotNewsConfig.DEFAULT_LIMIT)
    normalized_categories = normalize_categories(categories)
    rss_client = client or GoogleNewsRssClient()
    candidate_limit = top_n

    logger.info(
        "Fetching hot news. market=%s categories=%s days=%s limit=%s",
        market_key,
        ",".join(normalized_categories),
        days,
        top_n,
    )
    articles = rss_client.fetch(
        category_queries=build_category_queries(market_key, normalized_categories),
        lookback_days=days,
        locale=news_config["locale"],
        region=news_config["region"],
        ceid=news_config["ceid"],
    )
    all_articles = list(articles)
    include_default_categories = set(normalized_categories) != set(HotNewsConfig.DEFAULT_CATEGORIES)
    if include_default_categories:
        refill_articles = rss_client.fetch(
            category_queries=build_category_queries(market_key, HotNewsConfig.DEFAULT_CATEGORIES),
            lookback_days=days,
            locale=news_config["locale"],
            region=news_config["region"],
            ceid=news_config["ceid"],
        )
        all_articles.extend(refill_articles)

    for multiplier in (1, *HOT_NEWS_REFILL_MULTIPLIERS):
        query_limit = max(candidate_limit, top_n * multiplier)
        ranked = rank_articles(all_articles, market_key, limit=query_limit, lookback_days=days, now=now)
        records = [article_to_record(article, index, market_key) for index, article in enumerate(ranked, start=1)]
        deduped = deduplicate_story_records(records, limit=top_n)
        if len(deduped) >= top_n or query_limit >= len(all_articles):
            return deduped
    return deduped
