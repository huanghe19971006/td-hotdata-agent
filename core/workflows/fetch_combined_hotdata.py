import logging
from pathlib import Path
from typing import Any, Iterable

from core.analysis.market_strategies import get_market_strategy
from config.settings import CombinedHotdataConfig
from core.processing.story_dedup import deduplicate_story_records
from core.workflows.fetch_hot_news import fetch_hot_news_records
from core.workflows.fetch_social_hotdata import fetch_social_hotdata_records

logger = logging.getLogger(__name__)

COMBINED_REFILL_MULTIPLIERS = (5, 10, 20, 30)

def rank_combined_records(records: Iterable[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    return deduplicate_story_records(records, limit=max(1, limit))


def default_output_path(market: str, days: int, limit: int) -> Path:
    market_key = get_market_strategy(market).aliases[0]
    return Path(CombinedHotdataConfig.OUTPUT_DIR) / f"{market_key}-hot-top{limit}-last{days}d.json"


def fetch_combined_hotdata_records(
    market: str = "ph",
    days: int = 1,
    limit: int = 10,
    categories: list[str] | None = None,
    sources: list[str] | None = None,
    topic: str | None = None,
    news_records: list[dict[str, Any]] | None = None,
    social_records: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    strategy = get_market_strategy(market)
    market_key = strategy.aliases[0]

    top_n = max(1, limit)
    fetch_limit = max(1, top_n * 3 if topic else top_n)
    warnings: list[str] = []

    if news_records is not None:
        resolved_news = news_records
    else:
        try:
            resolved_news = fetch_hot_news_records(
                market=market_key,
                categories=categories,
                lookback_days=days,
                limit=fetch_limit,
            )
        except Exception as exc:
            resolved_news = []
            warning = f"news fetch failed: {exc}"
            warnings.append(warning)
            logger.exception("Combined hotdata news fetch failed.")

    if social_records is not None:
        resolved_social = social_records
    else:
        try:
            resolved_social = fetch_social_hotdata_records(
                market=market_key,
                sources=sources,
                lookback_days=days,
                limit=fetch_limit,
                topic=topic,
            )
        except FileNotFoundError as exc:
            resolved_social = []
            warning = f"social fetch skipped: {exc}"
            warnings.append(warning)
            logger.warning("Combined hotdata social fetch skipped: %s", exc)
        except Exception as exc:
            resolved_social = []
            warning = f"social fetch failed: {exc}"
            warnings.append(warning)
            logger.exception("Combined hotdata social fetch failed.")

    if not resolved_news and not resolved_social:
        raise RuntimeError("; ".join(warnings) or "No hotdata records fetched.")

    combined = rank_combined_records([*resolved_news, *resolved_social], top_n)
    if len(combined) < top_n and news_records is None and social_records is None:
        refill_news: list[dict[str, Any]] = []
        refill_social: list[dict[str, Any]] = []
        for multiplier in COMBINED_REFILL_MULTIPLIERS:
            refill_limit = max(fetch_limit + 1, top_n * multiplier)
            if len(combined) >= top_n:
                break
            try:
                refill_news = fetch_hot_news_records(
                    market=market_key,
                    categories=categories,
                    lookback_days=days,
                    limit=refill_limit,
                )
            except Exception as exc:
                warning = f"news refill failed: {exc}"
                warnings.append(warning)
                logger.exception("Combined hotdata news refill failed.")
                refill_news = []
            try:
                refill_social = fetch_social_hotdata_records(
                    market=market_key,
                    sources=sources,
                    lookback_days=days,
                    limit=refill_limit,
                    topic=topic,
                )
            except Exception as exc:
                warning = f"social refill failed: {exc}"
                warnings.append(warning)
                logger.exception("Combined hotdata social refill failed.")
                refill_social = []
            combined = rank_combined_records(
                [*resolved_news, *resolved_social, *refill_news, *refill_social],
                top_n,
            )
    return {
        "news_count": len(resolved_news),
        "social_count": len(resolved_social),
        "item_count": len(combined),
        "records": combined,
        "warnings": warnings,
    }
