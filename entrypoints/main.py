import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config.settings import HotNewsConfig, HotSocialConfig
from core.logging_setup import setup_logging
from core.analysis.market_strategies import MARKET_ALIASES
from core.db.repository import create_hotdata_job, insert_hotdata_records, make_hotdata_job_ref
from core.db.schema import ensure_database_schema
from core.workflows.chinese_enrichment import enrich_hotdata_records_with_chinese
from core.workflows.fetch_hot_news import fetch_hot_news_records
from core.workflows.fetch_social_hotdata import fetch_social_hotdata_records


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Fetch hot data and extract ad material elements.")
    parser.add_argument(
        "--fetch-news",
        action="store_true",
        help="Fetch recent Philippines hot news and convert it to ad material reference records.",
    )
    parser.add_argument(
        "--fetch-social",
        action="store_true",
        help="Fetch recent Philippines social signals via last30days and convert them to ad material records.",
    )
    parser.add_argument(
        "--market",
        choices=tuple(sorted(MARKET_ALIASES)),
        default="ph",
        help="Target market. Default: ph",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        help=(
            "Analyze first N posts, or fetch top N hot news when --fetch-news is used. "
            "0 means all posts for analysis, or HOT_NEWS_DEFAULT_LIMIT for news."
        ),
    )
    parser.add_argument(
        "--days",
        type=int,
        default=HotNewsConfig.DEFAULT_LOOKBACK_DAYS,
        help="Lookback days for --fetch-news. Default: HOT_NEWS_DEFAULT_LOOKBACK_DAYS.",
    )
    parser.add_argument(
        "--categories",
        default="",
        help=(
            "Comma-separated categories for --fetch-news. "
            "Default: HOT_NEWS_DEFAULT_CATEGORIES."
        ),
    )
    parser.add_argument(
        "--sources",
        default="",
        help=(
            "Comma-separated sources for --fetch-social, e.g. x,tiktok,instagram,youtube,reddit. "
            "Default: HOT_SOCIAL_DEFAULT_SOURCES."
        ),
    )
    return parser


def main() -> int:
    setup_logging()
    ensure_database_schema()
    args = build_parser().parse_args()

    try:
        if args.fetch_news:
            records = fetch_hot_news_records(
                market=args.market,
                categories=args.categories or None,
                lookback_days=args.days,
                limit=args.limit if args.limit > 0 else HotNewsConfig.DEFAULT_LIMIT,
            )
            records, warnings = enrich_hotdata_records_with_chinese(records, market=args.market)
            job_id = create_hotdata_job(
                job_type="news",
                market=args.market,
                status="completed",
                days=args.days,
                item_limit=args.limit if args.limit > 0 else HotNewsConfig.DEFAULT_LIMIT,
                categories=[item.strip() for item in args.categories.split(",") if item.strip()] or None,
                topic=None,
                sources=None,
                item_count=len(records),
                warnings=warnings,
            )
            insert_hotdata_records(job_id, records, "news", args.market)
            print(f"Hot news fetch complete. Output: {make_hotdata_job_ref(job_id)}")
            return 0

        if args.fetch_social:
            records = fetch_social_hotdata_records(
                market=args.market,
                sources=args.sources or None,
                lookback_days=args.days,
                limit=args.limit if args.limit > 0 else HotSocialConfig.DEFAULT_LIMIT,
            )
            records, warnings = enrich_hotdata_records_with_chinese(records, market=args.market)
            job_id = create_hotdata_job(
                job_type="social",
                market=args.market,
                status="completed",
                days=args.days,
                item_limit=args.limit if args.limit > 0 else HotSocialConfig.DEFAULT_LIMIT,
                categories=None,
                topic=None,
                sources=[item.strip() for item in args.sources.split(",") if item.strip()] or None,
                item_count=len(records),
                warnings=warnings,
            )
            insert_hotdata_records(job_id, records, "social", args.market)
            print(f"Social hotdata fetch complete. Output: {make_hotdata_job_ref(job_id)}")
            return 0

        print("Error: specify either --fetch-news or --fetch-social.", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 0

if __name__ == "__main__":
    raise SystemExit(main())
