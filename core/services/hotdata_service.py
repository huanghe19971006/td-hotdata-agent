from __future__ import annotations

import logging
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from typing import Any

from core.db.repository import (
    create_hotdata_job,
    get_hotdata_job,
    insert_hotdata_records,
    make_hotdata_job_ref,
    replace_hotdata_records,
    update_hotdata_job_enrichment_task,
)
from core.domain.hotdata import HotdataWarning
from core.processing.story_dedup import deduplicate_story_records
from core.workflows.hotspot_job_enrichment import enrich_hotspot_for_job_records
from core.workflows.platform_fetchers import fetch_hotdata_platform, normalize_hotdata_platforms

logger = logging.getLogger(__name__)


@dataclass
class HotdataFetchResult:
    output_path: str
    job_id: int
    item_count: int
    news_count: int = 0
    social_count: int = 0
    records: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    warning_items: list[HotdataWarning] = field(default_factory=list)
    enrichment_task: dict[str, Any] = field(default_factory=dict)
    platform_outputs: dict[str, dict[str, Any]] = field(default_factory=dict)


def start_hotspot_background_job(job_id: int, market: str) -> dict[str, Any]:
    queued_task = update_hotdata_job_enrichment_task(job_id, status="queued")

    def runner() -> None:
        try:
            update_hotdata_job_enrichment_task(job_id, status="running")
            run = get_hotdata_job(job_id)
            if not run:
                update_hotdata_job_enrichment_task(job_id, status="failed", error="Hotdata job not found.")
                return
            enriched_records, warnings = enrich_hotspot_for_job_records(run["records"], market)
            replace_hotdata_records(job_id, enriched_records, market)
            update_hotdata_job_enrichment_task(job_id, status="completed", warnings=warnings)
            if warnings:
                logger.warning("Hotspot enrichment warnings. job_id=%s warnings=%s", job_id, warnings)
        except Exception as exc:
            update_hotdata_job_enrichment_task(job_id, status="failed", error=str(exc))
            logger.exception("Unexpected async hotspot enrichment failure. job_id=%s", job_id)

    threading.Thread(target=runner, name=f"hotspot-job-{job_id}", daemon=True).start()
    return queued_task


def _job_type_for_platforms(platforms: list[str]) -> str:
    public_platforms = [platform for platform in platforms if platform in {"google", "x", "facebook"}]
    include_tiktok = "tiktok" in platforms
    if public_platforms and include_tiktok:
        return "combined"
    if include_tiktok:
        return "social"
    return "ai_public"


def fetch_hotdata_job(request: Any) -> HotdataFetchResult:
    if not str(request.market or "").strip():
        raise ValueError("Please select a market before fetching hotdata.")

    platforms = normalize_hotdata_platforms(request.platforms)
    records: list[dict[str, Any]] = []
    warning_items: list[HotdataWarning] = []
    platform_outputs: dict[str, dict[str, Any]] = {}
    social_count = 0
    per_platform_limit = max(1, int(request.limit))

    max_workers = min(4, len(platforms))
    with ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="hotdata-fetch") as executor:
        future_by_platform = {
            executor.submit(fetch_hotdata_platform, request, platform, limit=per_platform_limit): platform
            for platform in platforms
        }
        for future in as_completed(future_by_platform):
            platform = future_by_platform[future]
            try:
                result = future.result()
            except Exception as exc:
                logger.exception("Hotdata platform fetch failed. platform=%s", platform)
                warning_items.append(
                    HotdataWarning(stage="fetch", platform=platform, message=f"fetch failed: {exc}")
                )
                continue
            records.extend(result.records)
            warning_items.extend(result.warnings)
            platform_outputs.update(result.platform_outputs)
            social_count += int(result.social_count or 0)

    if not records:
        details = "; ".join(warning.as_message() for warning in warning_items)
        message = "No hotdata records fetched."
        if details:
            message = f"{message} {details}"
        raise RuntimeError(message)

    if len(platforms) > 1:
        records = deduplicate_story_records(records, limit=per_platform_limit * len(platforms))
    elif len(records) > per_platform_limit:
        records = records[:per_platform_limit]

    job_type = _job_type_for_platforms(platforms)
    warning_messages = [warning.as_message() for warning in warning_items]
    job_id = create_hotdata_job(
        job_type=job_type,
        market=request.market,
        status="completed",
        days=request.days,
        item_limit=request.limit,
        categories=None,
        topic=request.topic,
        sources=platforms,
        item_count=len(records),
        news_count=0,
        social_count=social_count,
        warnings=warning_messages,
    )
    insert_hotdata_records(job_id, records, job_type, request.market)
    result_path = make_hotdata_job_ref(job_id)
    enrichment_task = start_hotspot_background_job(job_id, request.market)

    return HotdataFetchResult(
        output_path=str(result_path),
        job_id=job_id,
        item_count=len(records),
        news_count=0,
        social_count=social_count,
        records=records,
        warnings=warning_messages,
        warning_items=warning_items,
        enrichment_task=enrichment_task,
        platform_outputs=platform_outputs,
    )
