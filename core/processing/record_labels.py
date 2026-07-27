from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from core.analysis.market_strategies import get_market_strategy
from core.workflows.content_types import normalize_content_type


MARKET_TOPIC_TERMS: dict[str, dict[str, tuple[str, ...]]] = {
    "ph": {
        "politics": ("election", "president", "government", "senate", "protest"),
        "living": ("fuel", "gasoline", "diesel", "commute", "tuition", "school", "inflation", "prices", "pamasahe"),
        "finance": ("loan", "credit", "bsp", "gcash", "maya", "fintech", "peso", "interest"),
        "consumption": ("shopping", "lazada", "shopee", "sale", "consumer"),
        "entertainment": ("concert", "celebrity", "movie", "music", "smartphone", "ai", "telco", "technology", "bini", "sb19"),
    },
    "mx": {
        "politics": ("election", "president", "government", "senate", "protest", "politica"),
        "living": ("inflacion", "gasolina", "transporte", "colegiatura", "despensa", "precio", "precios"),
        "finance": ("prestamo", "credito", "banxico", "fintech", "spei", "quincena", "remesas", "interes"),
        "consumption": ("shopping", "retail", "consumo", "oxxo", "coppel", "ofertas"),
        "entertainment": ("concierto", "futbol", "festival", "celebrity", "tecnologia", "smartphone", "ia"),
    },
    "pk": {
        "politics": ("election", "government", "protest", "politics"),
        "living": ("inflation", "mehngai", "petrol", "electricity", "bill", "school fee", "grocery", "utility"),
        "finance": ("loan", "credit", "sbp", "fintech", "easypaisa", "jazzcash", "rupee", "interest"),
        "consumption": ("shopping", "consumer", "eid", "retail", "mobile recharge"),
        "entertainment": ("psl", "cricket", "drama", "concert", "smartphone", "ai", "technology"),
    },
    "th": {
        "politics": ("election", "government", "protest", "การเมือง"),
        "living": ("inflation", "baht", "fuel", "school", "ค่าไฟ", "ค่าครองชีพ", "debt", "grocery"),
        "finance": ("loan", "credit", "fintech", "promptpay", "wallet", "app", "ดอกเบี้ย"),
        "consumption": ("shopping", "consumer", "discount", "ecommerce", "ผ่อน"),
        "entertainment": ("concert", "festival", "football", "smartphone", "ai", "technology", "คอนเสิร์ต"),
    },
    "id": {
        "politics": ("election", "government", "protest", "politik"),
        "living": ("inflasi", "bbm", "bensin", "sembako", "tagihan", "sekolah", "gaji", "biaya hidup"),
        "finance": ("pinjaman", "kredit", "pinjol", "fintech", "ovo", "dana", "gopay", "rupiah"),
        "consumption": ("shopping", "belanja", "diskon", "ecommerce", "konsumen"),
        "entertainment": ("konser", "festival", "sepak bola", "smartphone", "ai", "technology", "hiburan"),
    },
}

HIGH_RISK_TERMS = (
    "election", "president", "protest", "crime", "arrest", "police", "fraud", "scam",
    "dead", "death", "killed", "earthquake", "typhoon", "flood", "hospital", "cancer",
    "politics", "การเมือง", "politik",
    "money laundering", "illegal lending", "loan shark", "usury", "scam ring", "fraud scheme",
    "ponzi", "fake investment", "guaranteed profit", "raid", "regulator crackdown",
    "license revoked", "cease and desist", "blacklist", "sanction", "suicide", "self-harm",
    "murder", "rape", "abuse", "kidnapping", "terror", "bomb", "bank run", "bank collapse",
    "frozen withdrawals", "mass default", "medical emergency", "icu", "terminal illness", "funeral cost",
)
MEDIUM_RISK_TERMS = (
    "inflation", "interest rate", "debt", "default", "unemployment", "poverty", "relief",
    "emergency", "inflacion", "mehngai", "ค่าครองชีพ", "inflasi", "tagihan",
    "late payment", "overdue", "delinquent", "collection", "debt trap", "minimum payment",
    "penalty fee", "recession", "rate hike", "currency depreciation", "weak peso", "weak baht",
    "weak rupiah", "layoff", "job loss", "rent increase", "tuition hike", "hospital bill",
    "utility bill spike", "buy now pay later", "bnpl debt", "cash advance", "gambling debt",
    "aid", "relief goods", "donation drive", "homeless",
)

MARKET_TAGS = {
    "ph": "PH",
    "mx": "MX",
    "pk": "PK",
    "th": "TH",
    "id": "INA",
}


def _text(value: Any) -> str:
    return str(value or "").strip()


def _record_text(record: dict[str, Any]) -> str:
    creative_reference = record.get("creative_reference_elements") or {}
    ad_elements = record.get("ad_material_elements") or {}
    parts = [
        record.get("title"),
        record.get("summary"),
        creative_reference.get("news_title"),
        creative_reference.get("social_title"),
        record.get("source_content"),
        record.get("category"),
        ad_elements.get("hot_keyword"),
        ad_elements.get("context"),
        ad_elements.get("pain_point"),
    ]
    return " ".join(_text(part) for part in parts if _text(part)).lower()


def _includes_any(text: str, terms: tuple[str, ...]) -> bool:
    return any(term in text for term in terms)


def _matched_terms(text: str, terms: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(term for term in terms if term in text)


def _parse_datetime(raw: Any) -> datetime | None:
    value = _text(raw)
    if not value:
        return None
    try:
        normalized = value.replace("Z", "+00:00")
        parsed = datetime.fromisoformat(normalized)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed
    except ValueError:
        return None


def _heat_score_label(record: dict[str, Any]) -> str:
    hot_score = float(record.get("hot_score") or 0.0)
    normalized = max(10, min(100, int(((hot_score + 9.999) // 10) * 10 or 10)))
    return str(normalized)


def _content_type(record: dict[str, Any]) -> str:
    return normalize_content_type(_text(record.get("content_type")), default="其他")


def _freshness_result(record: dict[str, Any]) -> tuple[str, str]:
    published_at = _parse_datetime(record.get("date_posted"))
    if published_at is None:
        return "上升中", "缺少明确发布时间，按持续传播中的热点处理。"
    source_type = _text(record.get("source_type")).lower()
    social_heat = record.get("social_heat") or {}
    if not isinstance(social_heat, dict):
        social_heat = {}
    now = datetime.now(timezone.utc)
    age_hours = max(0.0, (now - published_at).total_seconds() / 3600)
    hot_score = float(record.get("hot_score") or 0.0)
    if source_type == "social":
        views_per_hour = float(social_heat.get("views_per_hour") or 0.0)
        discussion_per_hour = float(social_heat.get("discussion_per_hour") or 0.0)
        velocity_signal = float(social_heat.get("velocity_signal") or 0.0)
        if age_hours <= 24 and (velocity_signal >= 800 or views_per_hour >= 500 or discussion_per_hour >= 40):
            return "爆发中", (
                f"发布时间 {age_hours:.1f} 小时内，且传播增速较高。"
                f" 浏览/小时 {views_per_hour:.1f}，讨论信号/小时 {discussion_per_hour:.1f}。"
            )
        if age_hours <= 72 and (velocity_signal >= 120 or views_per_hour >= 80 or discussion_per_hour >= 8):
            return "上升中", (
                f"发布时间 {age_hours:.1f} 小时内，仍有持续传播。"
                f" 浏览/小时 {views_per_hour:.1f}，讨论信号/小时 {discussion_per_hour:.1f}。"
            )
        return "已过热", (
            f"发布时间 {age_hours:.1f} 小时，且当前传播增速偏低。"
            f" 浏览/小时 {views_per_hour:.1f}，讨论信号/小时 {discussion_per_hour:.1f}。"
        )
    if age_hours <= 24 and hot_score >= 60:
        return "爆发中", f"发布时间 {age_hours:.1f} 小时内，且热度达到 {hot_score:.1f}。"
    if age_hours <= 72:
        return "上升中", f"发布时间 {age_hours:.1f} 小时内，仍处于近期传播窗口。"
    return "已过热", f"发布时间已超过 {age_hours:.1f} 小时，热点时效性开始衰减。"


def _freshness_label(record: dict[str, Any]) -> str:
    return _freshness_result(record)[0]


def _today_new_hotspot(record: dict[str, Any]) -> bool:
    published_at = _parse_datetime(record.get("date_posted"))
    if published_at is None:
        return False
    return published_at.astimezone(timezone.utc).date() == datetime.now(timezone.utc).date()


def _ad_fit_components(
    record: dict[str, Any],
    *,
    risk_level: str,
    topic_tag: str,
    content_type: str,
    freshness_label: str,
) -> tuple[int, str, str, dict[str, int]]:
    text = _record_text(record)
    hot_score = max(0.0, min(100.0, float(record.get("hot_score") or 0.0)))

    if risk_level == "high":
        return 20, "不建议", "高风险热点直接降级，不建议进入金融广告批量生产。", {
            "safety": 0,
            "finance_relevance": 12,
            "heat": 5,
            "freshness": 3,
        }

    if risk_level == "medium":
        safety_score = 18
    else:
        safety_score = 35
        if topic_tag == "政治敏感":
            safety_score = 12

    finance_score = {
        "金融": 30,
        "生活压力": 27,
        "消费": 21,
        "娱乐科技": 14,
        "政治敏感": 4,
        "其他": 10,
    }.get(topic_tag, 10)
    if any(term in text for term in ("loan", "credit", "wallet", "payday", "salary", "tuition", "fuel", "bill", "installment", "cash advance", "gcash", "maya", "fintech")):
        finance_score = min(30, finance_score + 4)
    if content_type in {"政治与政务", "法律与政府"}:
        finance_score = max(0, finance_score - 6)
    elif content_type == "新闻与娱乐":
        finance_score = max(0, finance_score - 3)

    heat_score = min(20, round(hot_score * 0.2))
    freshness_score = {
        "爆发中": 15,
        "上升中": 11,
        "已过热": 5,
    }.get(freshness_label, 9)

    score = max(0, min(100, safety_score + finance_score + heat_score + freshness_score))
    if score >= 80:
        label = "推荐"
    elif score >= 50:
        label = "谨慎"
    else:
        label = "不建议"

    if label == "推荐":
        reason = (
            f"安全性较高，且具备较强金融转化相关性。"
            f" 安全 {safety_score}/35，相关性 {finance_score}/30，热度 {heat_score}/20，时效 {freshness_score}/15。"
        )
    elif label == "谨慎":
        reason = (
            f"存在一定风险或内容适配门槛，建议人工复核后投放。"
            f" 安全 {safety_score}/35，相关性 {finance_score}/30，热度 {heat_score}/20，时效 {freshness_score}/15。"
        )
    else:
        reason = (
            f"金融转化相关性偏弱，或安全/时效不足，不建议直接生产。"
            f" 安全 {safety_score}/35，相关性 {finance_score}/30，热度 {heat_score}/20，时效 {freshness_score}/15。"
        )

    return score, label, reason, {
        "safety": safety_score,
        "finance_relevance": finance_score,
        "heat": heat_score,
        "freshness": freshness_score,
    }


def classify_topic_tag(record: dict[str, Any], market: str) -> str:
    market_key = get_market_strategy(market).aliases[0]
    terms = MARKET_TOPIC_TERMS.get(market_key, MARKET_TOPIC_TERMS["ph"])
    text = _record_text(record)
    if _includes_any(text, terms["politics"]):
        return "政治敏感"
    if _includes_any(text, terms["living"]):
        return "生活压力"
    if _includes_any(text, terms["finance"]):
        return "金融"
    if _includes_any(text, terms["consumption"]):
        return "消费"
    if _includes_any(text, terms["entertainment"]):
        return "娱乐科技"
    return "其他"


def classify_risk_level(record: dict[str, Any]) -> str:
    text = _record_text(record)
    if _matched_terms(text, HIGH_RISK_TERMS):
        return "high"
    if _matched_terms(text, MEDIUM_RISK_TERMS):
        return "medium"
    return "low"


def classify_risk_details(record: dict[str, Any]) -> tuple[str, tuple[str, ...]]:
    text = _record_text(record)
    high_matches = _matched_terms(text, HIGH_RISK_TERMS)
    if high_matches:
        return "high", high_matches
    medium_matches = _matched_terms(text, MEDIUM_RISK_TERMS)
    if medium_matches:
        return "medium", medium_matches
    return "low", ()


def classify_risk_reason(level: str, matched_terms: tuple[str, ...] = ()) -> str:
    matched_suffix = f" 命中词：{', '.join(matched_terms[:5])}。" if matched_terms else ""
    if level == "high":
        return f"内容包含政治、犯罪、伤亡、灾害、医疗或金融违规等敏感线索。{matched_suffix}"
    if level == "medium":
        return f"内容涉及通胀、债务、催收、失业或社会压力等敏感场景，生成金融广告时建议人工确认表述。{matched_suffix}"
    return "未命中明显敏感内容，可正常进入生产。"


def annotate_record_labels(record: dict[str, Any], market: str) -> dict[str, Any]:
    annotated = dict(record)
    market_key = get_market_strategy(market).aliases[0]
    topic_tag = classify_topic_tag(annotated, market)
    risk_level, risk_matches = classify_risk_details(annotated)
    content_type = _content_type(annotated)
    freshness_label, freshness_reason = _freshness_result(annotated)
    ad_fit_score, ad_fit_label, ad_fit_reason, ad_fit_breakdown = _ad_fit_components(
        annotated,
        risk_level=risk_level,
        topic_tag=topic_tag,
        content_type=content_type,
        freshness_label=freshness_label,
    )
    annotated["topic_tag"] = topic_tag
    annotated["risk_level"] = risk_level
    annotated["risk_reason"] = classify_risk_reason(risk_level, risk_matches)
    annotated["risk_matched_terms"] = list(risk_matches)
    annotated["today_new_hotspot"] = _today_new_hotspot(annotated)
    annotated["heat_score_label"] = _heat_score_label(annotated)
    annotated["ad_fit_score"] = ad_fit_score
    annotated["ad_fit_label"] = ad_fit_label
    annotated["ad_fit_reason"] = ad_fit_reason
    annotated["ad_fit_breakdown"] = ad_fit_breakdown
    annotated["freshness_label"] = freshness_label
    annotated["freshness_reason"] = freshness_reason
    annotated["market_tag"] = MARKET_TAGS.get(market_key, market_key.upper())
    annotated["content_type"] = content_type
    return annotated
