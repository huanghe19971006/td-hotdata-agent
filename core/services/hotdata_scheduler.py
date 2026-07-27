from __future__ import annotations

import logging
import threading
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from config.settings import RetentionConfig
from config.market_profiles import MARKET_PROFILES
from core.db.repository import cleanup_expired_hotdata
from core.services.hotdata_service import fetch_hotdata_job
from core.workflows.platform_fetchers.registry import FETCHERS

logger = logging.getLogger(__name__)

SCHEDULE_TIMES = {(0, 0), (12, 0)}
SCHEDULE_TIMEZONE = ZoneInfo("Asia/Shanghai")
SCHEDULE_PLATFORMS = ["google", "x", "facebook", "tiktok"]
SCHEDULE_LIMIT = 10
SCHEDULE_POLL_SECONDS = 30


def _parse_cleanup_time(raw: str) -> tuple[int, int]:
    text = (raw or "").strip()
    try:
        hour_text, minute_text = text.split(":", 1)
        hour = max(0, min(23, int(hour_text)))
        minute = max(0, min(59, int(minute_text)))
        return hour, minute
    except (ValueError, TypeError):
        logger.warning("Invalid HOTDATA_RETENTION_CLEANUP_TIME=%s, falling back to 03:30", raw)
        return 3, 30


RETENTION_CLEANUP_TIME = _parse_cleanup_time(RetentionConfig.HOTDATA_RETENTION_CLEANUP_TIME)

_scheduler_thread: threading.Thread | None = None
_scheduler_stop_event = threading.Event()
_scheduler_run_lock = threading.Lock()
_triggered_slots: set[str] = set()


def _scheduled_days_by_platform() -> dict[str, int]:
    return {
        platform: FETCHERS[platform].capability.min_days
        for platform in SCHEDULE_PLATFORMS
        if platform in FETCHERS
    }


def _scheduled_request(market: str) -> SimpleNamespace:
    profile = MARKET_PROFILES[market]
    days_by_platform = _scheduled_days_by_platform()
    return SimpleNamespace(
        market=market,
        country=profile.get("country_code"),
        platforms=list(SCHEDULE_PLATFORMS),
        topic=None,
        days=min(days_by_platform.values()) if days_by_platform else 1,
        days_by_platform=days_by_platform,
        limit=SCHEDULE_LIMIT,
        output_path=None,
    )


def _run_scheduled_fetch(slot_key: str) -> None:
    if not _scheduler_run_lock.acquire(blocking=False):
        logger.warning("Scheduled hotdata fetch skipped because previous run is still active. slot=%s", slot_key)
        return
    try:
        logger.info(
            "Scheduled hotdata fetch started. slot=%s markets=%s platforms=%s days_by_platform=%s limit=%s",
            slot_key,
            ",".join(MARKET_PROFILES),
            ",".join(SCHEDULE_PLATFORMS),
            _scheduled_days_by_platform(),
            SCHEDULE_LIMIT,
        )
        for market in MARKET_PROFILES:
            try:
                result = fetch_hotdata_job(_scheduled_request(market))
                logger.info(
                    "Scheduled hotdata fetch completed. slot=%s market=%s job_id=%s item_count=%s warnings=%s",
                    slot_key,
                    market,
                    result.job_id,
                    result.item_count,
                    result.warnings,
                )
            except Exception:
                logger.exception("Scheduled hotdata fetch failed. slot=%s market=%s", slot_key, market)
    finally:
        _scheduler_run_lock.release()


def _run_retention_cleanup(slot_key: str) -> None:
    try:
        deleted_counts = cleanup_expired_hotdata()
        logger.info(
            "Hotdata retention cleanup completed. slot=%s retention_days=%s deleted=%s",
            slot_key,
            RetentionConfig.HOTDATA_RETENTION_DAYS,
            deleted_counts,
        )
    except Exception:
        logger.exception("Hotdata retention cleanup failed. slot=%s", slot_key)


def _scheduler_loop() -> None:
    logger.info(
        "Hotdata scheduler started. times=%s cleanup_time=%s timezone=%s",
        sorted(SCHEDULE_TIMES),
        RETENTION_CLEANUP_TIME,
        SCHEDULE_TIMEZONE,
    )
    while not _scheduler_stop_event.is_set():
        now = datetime.now(SCHEDULE_TIMEZONE)
        slot = (now.hour, now.minute)
        slot_key = now.strftime("%Y-%m-%d %H:%M")
        if slot in SCHEDULE_TIMES and slot_key not in _triggered_slots:
            _triggered_slots.add(slot_key)
            threading.Thread(
                target=_run_scheduled_fetch,
                args=(slot_key,),
                name=f"hotdata-scheduled-fetch-{slot_key}",
                daemon=True,
            ).start()
        if slot == RETENTION_CLEANUP_TIME and slot_key not in _triggered_slots:
            _triggered_slots.add(slot_key)
            threading.Thread(
                target=_run_retention_cleanup,
                args=(slot_key,),
                name=f"hotdata-retention-cleanup-{slot_key}",
                daemon=True,
            ).start()

        # Keep memory bounded without losing same-day duplicate protection.
        if len(_triggered_slots) > 16:
            cutoff_prefix = now.strftime("%Y-%m-%d")
            _triggered_slots.intersection_update(
                key for key in _triggered_slots if key.startswith(cutoff_prefix)
            )

        _scheduler_stop_event.wait(SCHEDULE_POLL_SECONDS)
    logger.info("Hotdata scheduler stopped.")


def start_hotdata_scheduler() -> None:
    global _scheduler_thread
    if _scheduler_thread and _scheduler_thread.is_alive():
        return
    _scheduler_stop_event.clear()
    _scheduler_thread = threading.Thread(target=_scheduler_loop, name="hotdata-scheduler", daemon=True)
    _scheduler_thread.start()


def stop_hotdata_scheduler() -> None:
    _scheduler_stop_event.set()
    if _scheduler_thread and _scheduler_thread.is_alive():
        _scheduler_thread.join(timeout=5)
