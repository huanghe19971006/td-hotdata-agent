from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from core.db.mysql import connect_mysql
from config.settings import RetentionConfig
from core.workflows.content_types import content_type_filter_values, normalize_content_type


DB_HOTDATA_REF_RE = re.compile(r"^db://hotdata-jobs/(?P<job_id>\d+)$")
DB_PROMPT_REF_RE = re.compile(r"^db://prompt-jobs/(?P<job_id>\d+)$")
SYSTEM_ACTOR = "system"
SELECTION_JOB_TYPE = "selection"


def _json_default(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def _json_load(value: Any, fallback: Any) -> Any:
    if value is None:
        return fallback
    if isinstance(value, str):
        return json.loads(value)
    return value


def _parse_datetime_value(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value
    text = str(value).strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = f"{text[:-1]}+00:00"
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def _datetime_sort_value(value: Any) -> datetime:
    parsed = _parse_datetime_value(value)
    if parsed is None:
        return datetime.min.replace(tzinfo=timezone.utc)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _record_hotspot_time(record: dict[str, Any]) -> str | None:
    for key in ("date_posted", "published_at"):
        value = str(record.get(key) or "").strip()
        if value:
            return value
    source_metadata = record.get("source_metadata") or {}
    if not isinstance(source_metadata, dict):
        return None
    for key in ("published_at", "publish_time", "created_at", "timestamp"):
        value = str(source_metadata.get(key) or "").strip()
        if value:
            return value
    return None


def _normalize_market_tag(value: Any) -> str:
    normalized = str(value or "").strip().lower()
    if not normalized:
        return ""
    if normalized in ("id", "ina"):
        return "INA"
    return normalized.upper()


def _risk_level_of(record: dict[str, Any]) -> str:
    value = str(record.get("risk_level") or "").strip().lower()
    return value if value in ("low", "medium", "high") else "low"


def _ad_fit_label_of(record: dict[str, Any]) -> str:
    explicit = str(record.get("ad_fit_label") or "").strip()
    if explicit:
        return explicit
    risk = _risk_level_of(record)
    if risk == "high":
        return "不建议"
    if risk == "medium":
        return "谨慎"
    return "推荐"


def _freshness_label_of(record: dict[str, Any]) -> str:
    return str(record.get("freshness_label") or "").strip() or "上升中"


def _content_type_of(record: dict[str, Any]) -> str:
    return normalize_content_type(str(record.get("content_type") or "").strip(), default="其他")


def _market_tag_of(record: dict[str, Any], fallback_market: str | None = None) -> str:
    for value in (
        record.get("market_tag"),
        record.get("market"),
        (record.get("ad_material_elements") or {}).get("market") if isinstance(record.get("ad_material_elements"), dict) else None,
        fallback_market,
    ):
        tag = _normalize_market_tag(value)
        if tag:
            return tag
    return "UNKNOWN"


_SOURCE_PLATFORM_LABELS = {
    "ai_public": "公开榜单",
    "facebook": "Facebook",
    "google": "Google",
    "google_news": "新闻",
    "news": "新闻",
    "social": "TikTok",
    "tiktok": "TikTok",
    "twitter": "X",
    "x": "X",
}


def _source_platform_label_of(record: dict[str, Any], fallback_kind: str | None = None) -> str:
    source_type = str(record.get("source_type") or "").strip().lower()
    if source_type == "social":
        return "TikTok"
    explicit = str(record.get("source_platform") or "").strip()
    if explicit:
        return _SOURCE_PLATFORM_LABELS.get(explicit.lower(), explicit)
    if source_type in _SOURCE_PLATFORM_LABELS:
        return _SOURCE_PLATFORM_LABELS[source_type]
    platform = str(record.get("platform") or "").strip().lower()
    if platform:
        return _SOURCE_PLATFORM_LABELS.get(platform, platform)
    if fallback_kind:
        return _SOURCE_PLATFORM_LABELS.get(fallback_kind, fallback_kind)
    return "hotdata"


def _record_matches_hotdata_filters(
    record: dict[str, Any],
    *,
    fallback_kind: str | None,
    fallback_market: str | None,
    source_platform: str | None = None,
    freshness_label: str | None = None,
    ad_fit_label: str | None = None,
    content_type: str | None = None,
    market_tag: str | None = None,
    risk_level: str | None = None,
    start_time: str | None = None,
    end_time: str | None = None,
    keyword: str | None = None,
) -> bool:
    if keyword:
        hotspot_cn = record.get("hotspot_cn") if isinstance(record.get("hotspot_cn"), dict) else {}
        haystack = " ".join(
            str(value or "")
            for value in (
                record.get("title"),
                record.get("source_content"),
                record.get("post_id"),
                hotspot_cn.get("title"),
                hotspot_cn.get("summary"),
            )
        ).lower()
        if keyword.strip().lower() not in haystack:
            return False
    if source_platform and _source_platform_label_of(record, fallback_kind) != source_platform:
        return False
    if freshness_label and _freshness_label_of(record) != freshness_label:
        return False
    if ad_fit_label and _ad_fit_label_of(record) != ad_fit_label:
        return False
    if content_type and _content_type_of(record) != content_type:
        return False
    if market_tag and _market_tag_of(record, fallback_market) != market_tag:
        return False
    if risk_level and _risk_level_of(record) != risk_level:
        return False

    hotspot_time = _record_hotspot_time(record)
    if start_time and _datetime_sort_value(hotspot_time) < _datetime_sort_value(start_time):
        return False
    if end_time and _datetime_sort_value(hotspot_time) > _datetime_sort_value(end_time):
        return False
    return True


def make_hotdata_job_ref(job_id: int) -> str:
    return f"db://hotdata-jobs/{job_id}"


def make_prompt_job_ref(job_id: int) -> str:
    return f"db://prompt-jobs/{job_id}"


def _new_uuid() -> str:
    return str(uuid.uuid4())


def cleanup_expired_hotdata(*, retention_days: int | None = None) -> dict[str, int]:
    resolved_retention_days = max(1, int(retention_days or RetentionConfig.HOTDATA_RETENTION_DAYS))
    cutoff = datetime.now(timezone.utc) - timedelta(days=resolved_retention_days)
    deleted_counts = {
        "ad_element_records": 0,
        "hotdata_records": 0,
        "hotdata_jobs": 0,
    }

    with connect_mysql() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                DELETE aer
                FROM hot_material_ad_element_record aer
                JOIN hot_material_hotdata_record hr ON hr.id = aer.hotdata_record_id
                WHERE hr.created_at < %s
                """,
                (cutoff,),
            )
            deleted_counts["ad_element_records"] = int(cursor.rowcount or 0)

            cursor.execute(
                """
                DELETE FROM hot_material_hotdata_record
                WHERE created_at < %s
                """,
                (cutoff,),
            )
            deleted_counts["hotdata_records"] = int(cursor.rowcount or 0)

            cursor.execute(
                """
                DELETE FROM hot_material_hotdata_job
                WHERE created_at < %s
                """,
                (cutoff,),
            )
            deleted_counts["hotdata_jobs"] = int(cursor.rowcount or 0)

        connection.commit()

    return deleted_counts


def create_hotdata_job(
    *,
    job_type: str,
    market: str,
    status: str,
    days: int | None,
    item_limit: int | None,
    categories: list[str] | None,
    topic: str | None,
    sources: list[str] | None,
    item_count: int | None,
    warnings: list[str] | None,
    news_count: int | None = None,
    social_count: int | None = None,
    error_message: str | None = None,
) -> int:
    with connect_mysql() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO hot_material_hotdata_job (
                    material_hotdata_job_uuid, job_type, market, job_status, days, item_limit, categories_json,
                    topic, sources_json, ui_state_json, output_path, item_count, news_count, social_count,
                    warnings_json, error_message, created_by, updated_by,
                    started_at, finished_at
                ) VALUES (%s, %s, %s, %s, %s, %s, CAST(%s AS JSON), %s, CAST(%s AS JSON), CAST(%s AS JSON), %s, %s, %s, %s, CAST(%s AS JSON), %s, %s, %s, NOW(3), NOW(3))
                """,
                (
                    _new_uuid(),
                    job_type,
                    market,
                    status,
                    days,
                    item_limit,
                    _json_default(categories or []),
                    topic,
                    _json_default(sources or []),
                    _json_default({}),
                    None,
                    item_count,
                    news_count,
                    social_count,
                    _json_default(warnings or []),
                    error_message,
                    SYSTEM_ACTOR,
                    SYSTEM_ACTOR,
                ),
            )
            job_id = int(cursor.lastrowid)
            cursor.execute(
                "UPDATE hot_material_hotdata_job SET output_path=%s, updated_by=%s, version=version+1 WHERE id=%s AND is_deleted=0",
                (make_hotdata_job_ref(job_id), SYSTEM_ACTOR, job_id),
            )
        connection.commit()
    return job_id


def create_hotdata_selection_job(
    *,
    market: str,
    items: list[dict[str, Any]],
) -> dict[str, Any]:
    normalized_items: list[tuple[int, str]] = []
    seen: set[tuple[int, str]] = set()
    for item in items:
        try:
            job_id = int(item.get("job_id") or item.get("jobId"))
        except (TypeError, ValueError):
            continue
        post_id = str(item.get("post_id") or item.get("postId") or "").strip()
        key = (job_id, post_id)
        if not post_id or key in seen:
            continue
        seen.add(key)
        normalized_items.append(key)
    if not normalized_items:
        raise ValueError("No valid hotdata records were selected.")

    selected_records: list[dict[str, Any]] = []
    source_job_ids: set[int] = set()
    for source_job_id, post_id in normalized_items:
        record = get_hotdata_record(source_job_id, post_id)
        if not record:
            continue
        snapshot = dict(record)
        snapshot.setdefault("source_metadata", {})
        if isinstance(snapshot["source_metadata"], dict):
            snapshot["source_metadata"] = {
                **snapshot["source_metadata"],
                "selection_source_job_id": source_job_id,
                "selection_source_post_id": post_id,
            }
        snapshot["selection_source_job_id"] = source_job_id
        snapshot["selection_source_post_id"] = post_id
        selected_records.append(snapshot)
        source_job_ids.add(source_job_id)
    if not selected_records:
        raise ValueError("Selected hotdata records no longer exist.")

    selection_market = market.strip().lower() or str(selected_records[0].get("market") or "").strip().lower()
    if not selection_market:
        selection_market = "ph"

    job_id = create_hotdata_job(
        job_type=SELECTION_JOB_TYPE,
        market=selection_market,
        status="completed",
        days=None,
        item_limit=len(selected_records),
        categories=None,
        topic=None,
        sources=[f"job:{source_job_id}" for source_job_id in sorted(source_job_ids)],
        item_count=len(selected_records),
        news_count=0,
        social_count=0,
        warnings=[],
    )
    insert_hotdata_records(job_id, selected_records, SELECTION_JOB_TYPE, selection_market)
    run = get_hotdata_job(job_id)
    if not run:
        raise RuntimeError("Failed to create hotdata selection job.")
    return run


def insert_hotdata_records(job_id: int, records: list[dict[str, Any]], source_type: str, market: str) -> list[int]:
    record_ids: list[int] = []
    with connect_mysql() as connection:
        with connection.cursor() as cursor:
            for record in records:
                cursor.execute(
                    """
                    INSERT INTO hot_material_hotdata_record (
                        material_hotdata_record_uuid, job_id, source_type, platform, market, post_id, source_url, source_name,
                        title, source_content, category, hot_score, published_at, record_json,
                        hotspot_cn_json, creative_reference_json, created_by, updated_by
                    ) VALUES (
                        %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                        CAST(%s AS JSON), CAST(%s AS JSON), CAST(%s AS JSON), %s, %s
                    )
                    """,
                    (
                        _new_uuid(),
                        job_id,
                        source_type,
                        record.get("platform"),
                        market,
                        str(record.get("post_id") or ""),
                        record.get("source_url") or record.get("url"),
                        record.get("source_name"),
                        record.get("title"),
                        record.get("source_content"),
                        record.get("category"),
                        record.get("hot_score"),
                        _parse_datetime_value(record.get("published_at") or record.get("date_posted")),
                        _json_default(record),
                        _json_default(record.get("hotspot_cn") or {}),
                        _json_default(record.get("creative_reference_elements") or {}),
                        SYSTEM_ACTOR,
                        SYSTEM_ACTOR,
                    ),
                )
                record_id = int(cursor.lastrowid)
                record_ids.append(record_id)
                ad_elements = record.get("ad_material_elements")
                if ad_elements:
                    cursor.execute(
                        """
                        INSERT INTO hot_material_ad_element_record (
                            material_ad_element_record_uuid, hotdata_record_id, version_no, market, hot_keyword,
                            ad_material_elements_json, ad_material_elements_cn_json, notes, created_by, updated_by
                        ) VALUES (%s, %s, 1, %s, %s, CAST(%s AS JSON), CAST(%s AS JSON), %s, %s, %s)
                        """,
                        (
                            _new_uuid(),
                            record_id,
                            market,
                            (ad_elements or {}).get("hot_keyword"),
                            _json_default(ad_elements),
                            _json_default({}),
                            None,
                            SYSTEM_ACTOR,
                            SYSTEM_ACTOR,
                        ),
                    )
        connection.commit()
    return record_ids


def replace_hotdata_record(job_id: int, post_id: str, record: dict[str, Any], market: str) -> None:
    with connect_mysql() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE hot_material_hotdata_record
                SET record_json=CAST(%s AS JSON), hotspot_cn_json=CAST(%s AS JSON), creative_reference_json=CAST(%s AS JSON),
                    updated_by=%s, version=version+1
                WHERE job_id=%s AND post_id=%s AND is_deleted=0
                """,
                (
                    _json_default(record),
                    _json_default(record.get("hotspot_cn") or {}),
                    _json_default(record.get("creative_reference_elements") or {}),
                    SYSTEM_ACTOR,
                    job_id,
                    post_id,
                ),
            )
            ad_elements = record.get("ad_material_elements")
            if ad_elements:
                cursor.execute(
                    "SELECT id FROM hot_material_hotdata_record WHERE job_id=%s AND post_id=%s AND is_deleted=0",
                    (job_id, post_id),
                )
                hotdata_row = cursor.fetchone()
                hotdata_record_id = int(hotdata_row["id"]) if hotdata_row and hotdata_row.get("id") else None
                if hotdata_record_id is not None:
                    cursor.execute(
                        "SELECT id FROM hot_material_ad_element_record WHERE hotdata_record_id=%s AND is_deleted=0 ORDER BY id DESC LIMIT 1",
                        (hotdata_record_id,),
                    )
                    ad_row = cursor.fetchone()
                    if ad_row and ad_row.get("id"):
                        cursor.execute(
                            """
                            UPDATE hot_material_ad_element_record
                            SET ad_material_elements_json=CAST(%s AS JSON), ad_material_elements_cn_json=CAST(%s AS JSON),
                                market=%s, hot_keyword=%s, updated_by=%s, version=version+1
                            WHERE id=%s AND is_deleted=0
                            """,
                            (
                                _json_default(ad_elements),
                                _json_default(record.get("ad_material_elements_cn") or {}),
                                market,
                                (ad_elements or {}).get("hot_keyword"),
                                SYSTEM_ACTOR,
                                int(ad_row["id"]),
                            ),
                        )
                    else:
                        cursor.execute(
                            """
                            INSERT INTO hot_material_ad_element_record (
                                material_ad_element_record_uuid, hotdata_record_id, version_no, market, hot_keyword,
                                ad_material_elements_json, ad_material_elements_cn_json, notes, created_by, updated_by
                            ) VALUES (%s, %s, 1, %s, %s, CAST(%s AS JSON), CAST(%s AS JSON), %s, %s, %s)
                            """,
                            (
                                _new_uuid(),
                                hotdata_record_id,
                                market,
                                (ad_elements or {}).get("hot_keyword"),
                                _json_default(ad_elements),
                                _json_default(record.get("ad_material_elements_cn") or {}),
                                None,
                                SYSTEM_ACTOR,
                                SYSTEM_ACTOR,
                            ),
                        )
        connection.commit()


def replace_hotdata_records(job_id: int, records: list[dict[str, Any]], market: str) -> None:
    for record in records:
        replace_hotdata_record(job_id, str(record.get("post_id") or ""), record, market)


def create_prompt_job(*, market: str, asset_type: str, input_ref: str, prompt_count: int) -> int:
    with connect_mysql() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO hot_material_prompt_job (
                    material_prompt_job_uuid, market, asset_type, job_status, input_path, output_path, input_ref, output_ref, ui_state_json, prompt_count,
                    created_by, updated_by
                ) VALUES (%s, %s, %s, 'completed', %s, %s, %s, %s, CAST(%s AS JSON), %s, %s, %s)
                """,
                (_new_uuid(), market, asset_type, input_ref, None, input_ref, None, _json_default({}), prompt_count, SYSTEM_ACTOR, SYSTEM_ACTOR),
            )
            job_id = int(cursor.lastrowid)
            cursor.execute(
                "UPDATE hot_material_prompt_job SET output_path=%s, output_ref=%s, updated_by=%s, version=version+1 WHERE id=%s AND is_deleted=0",
                (make_prompt_job_ref(job_id), make_prompt_job_ref(job_id), SYSTEM_ACTOR, job_id),
            )
        connection.commit()
    return job_id


def insert_prompt_records(prompt_job_id: int, prompts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    created: list[dict[str, Any]] = []
    with connect_mysql() as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT input_ref FROM hot_material_prompt_job WHERE id=%s AND is_deleted=0", (prompt_job_id,))
            prompt_job_row = cursor.fetchone() or {}
            input_ref = str(prompt_job_row.get("input_ref") or "")
            hotdata_record_by_post_id: dict[str, int] = {}
            ad_record_by_hotdata_id: dict[int, int] = {}
            matched = DB_HOTDATA_REF_RE.match(input_ref)
            if matched:
                hotdata_job_id = int(matched.group("job_id"))
                cursor.execute(
                    """
                    SELECT id, post_id
                    FROM hot_material_hotdata_record
                    WHERE job_id=%s AND is_deleted=0
                    """,
                    (hotdata_job_id,),
                )
                for row in cursor.fetchall():
                    if row.get("post_id") is not None and row.get("id") is not None:
                        hotdata_record_by_post_id[str(row["post_id"])] = int(row["id"])
                if hotdata_record_by_post_id:
                    hotdata_ids = tuple(hotdata_record_by_post_id.values())
                    cursor.execute(
                        """
                        SELECT hotdata_record_id, MAX(id) AS id
                        FROM hot_material_ad_element_record
                        WHERE hotdata_record_id IN ({placeholders}) AND is_deleted=0
                        GROUP BY hotdata_record_id
                        """.format(placeholders=", ".join(["%s"] * len(hotdata_ids))),
                        hotdata_ids,
                    )
                    for row in cursor.fetchall():
                        if row.get("hotdata_record_id") is not None and row.get("id") is not None:
                            ad_record_by_hotdata_id[int(row["hotdata_record_id"])] = int(row["id"])
            for prompt in prompts:
                post_id = str(prompt.get("post_id") or "")
                dimension_id = prompt.get("image_prompt_dimension_id")
                hotdata_record_id = hotdata_record_by_post_id.get(post_id)
                ad_material_record_id = (
                    ad_record_by_hotdata_id.get(hotdata_record_id) if hotdata_record_id is not None else None
                )
                cursor.execute(
                    """
                    INSERT INTO hot_material_prompt_record (
                        material_prompt_record_uuid, prompt_job_id, hotdata_record_id, ad_material_record_id, post_id,
                        image_prompt_dimension_id, image_prompt_dimension_name,
                        general_image_prompt, prompt_cn_json, prompt_record_json, created_by, updated_by
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, CAST(%s AS JSON), CAST(%s AS JSON), %s, %s)
                    """,
                    (
                        _new_uuid(),
                        prompt_job_id,
                        hotdata_record_id,
                        ad_material_record_id,
                        post_id,
                        dimension_id,
                        prompt.get("image_prompt_dimension_name"),
                        str(prompt.get("general_image_prompt") or ""),
                        _json_default(prompt.get("prompt_cn") or {}),
                        _json_default(prompt),
                        SYSTEM_ACTOR,
                        SYSTEM_ACTOR,
                    ),
                )
                created.append(
                    {
                        "id": int(cursor.lastrowid),
                        "post_id": post_id,
                        "image_prompt_dimension_id": str(dimension_id or ""),
                    }
                )
            cursor.execute(
                "UPDATE hot_material_prompt_job SET prompt_count=%s, updated_by=%s, version=version+1 WHERE id=%s AND is_deleted=0",
                (len(prompts), SYSTEM_ACTOR, prompt_job_id),
            )
        connection.commit()
    return created


def replace_prompt_records(prompt_job_id: int, prompts: list[dict[str, Any]]) -> None:
    with connect_mysql() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE hot_material_prompt_record
                SET is_deleted=1, updated_by=%s, version=version+1
                WHERE prompt_job_id=%s AND is_deleted=0
                """,
                (SYSTEM_ACTOR, prompt_job_id),
            )
        connection.commit()
    insert_prompt_records(prompt_job_id, prompts)


def get_hotdata_records_by_job(job_id: int) -> list[dict[str, Any]]:
    with connect_mysql() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT record_json FROM hot_material_hotdata_record WHERE job_id=%s AND is_deleted=0 ORDER BY id ASC",
                (job_id,),
            )
            rows = cursor.fetchall()
    return [json.loads(row["record_json"]) if isinstance(row["record_json"], str) else row["record_json"] for row in rows]


def get_hotdata_record(job_id: int, post_id: str) -> dict[str, Any] | None:
    with connect_mysql() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT record_json FROM hot_material_hotdata_record WHERE job_id=%s AND post_id=%s AND is_deleted=0 LIMIT 1",
                (job_id, post_id),
            )
            row = cursor.fetchone()
    if not row:
        return None
    value = row["record_json"]
    return json.loads(value) if isinstance(value, str) else value


def get_prompt_records_by_job(job_id: int) -> list[dict[str, Any]]:
    with connect_mysql() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT prompt_record_json FROM hot_material_prompt_record WHERE prompt_job_id=%s AND is_deleted=0 ORDER BY id ASC",
                (job_id,),
            )
            rows = cursor.fetchall()
    return [json.loads(row["prompt_record_json"]) if isinstance(row["prompt_record_json"], str) else row["prompt_record_json"] for row in rows]


def get_prompt_record_lookup(prompt_job_id: int) -> dict[tuple[str, str], int]:
    with connect_mysql() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT id, post_id, image_prompt_dimension_id
                FROM hot_material_prompt_record
                WHERE prompt_job_id=%s AND is_deleted=0
                """,
                (prompt_job_id,),
            )
            rows = cursor.fetchall()
    lookup: dict[tuple[str, str], int] = {}
    for row in rows:
        if row.get("id") is None:
            continue
        lookup[(str(row.get("post_id") or ""), str(row.get("image_prompt_dimension_id") or ""))] = int(row["id"])
    return lookup


def _default_production_status(record: dict[str, Any]) -> str:
    return "elements_generated" if record.get("ad_material_elements") else "pending"


def _merge_hotdata_run_state(row: dict[str, Any], records: list[dict[str, Any]]) -> dict[str, Any]:
    ui_state = _json_load(row.get("ui_state_json"), {})
    if not isinstance(ui_state, dict):
        ui_state = {}
    return {
        "id": f'{row["job_type"]}-{row["id"]}',
        "jobId": int(row["id"]),
        "kind": row["job_type"],
        "createdAt": row["created_at"].isoformat() if row.get("created_at") else "",
        "market": row["market"],
        "topic": row.get("topic"),
        "outputPath": row["output_path"],
        "itemCount": int(row["item_count"] or len(records)),
        "newsCount": int(row.get("news_count") or 0),
        "socialCount": int(row.get("social_count") or 0),
        "warnings": _json_load(row.get("warnings_json"), []),
        "enrichmentTask": ui_state.get("enrichmentTask") or {},
        "selectedPostIds": ui_state.get("selectedPostIds") or [],
        "activePostId": ui_state.get("activePostId"),
        "records": records,
    }


def list_recent_hotdata_jobs(
    limit: int | None = 10,
    *,
    source_platform: str | None = None,
    freshness_label: str | None = None,
    ad_fit_label: str | None = None,
    content_type: str | None = None,
    market_tag: str | None = None,
    risk_level: str | None = None,
    start_time: str | None = None,
    end_time: str | None = None,
    keyword: str | None = None,
) -> list[dict[str, Any]]:
    limit_clause = ""
    params: tuple[Any, ...] = ()
    if limit is not None and limit > 0:
        limit_clause = "LIMIT %s"
        params = (limit,)

    with connect_mysql() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT id, job_type, market, topic, output_path, item_count, news_count, social_count, warnings_json, created_at
                , ui_state_json
                FROM hot_material_hotdata_job
                WHERE is_deleted=0 AND job_type<>%s
                ORDER BY created_at DESC, id DESC
                {limit_clause}
                """,
                (SELECTION_JOB_TYPE, *params),
            )
            rows = cursor.fetchall()

    runs: list[dict[str, Any]] = []
    for row in rows:
        records = get_hotdata_records_by_job(int(row["id"]))
        records = [
            record
            for record in records
            if _record_matches_hotdata_filters(
                record,
                fallback_kind=str(row.get("job_type") or ""),
                fallback_market=str(row.get("market") or ""),
                source_platform=source_platform,
                freshness_label=freshness_label,
                ad_fit_label=ad_fit_label,
                content_type=content_type,
                market_tag=market_tag,
                risk_level=risk_level,
                start_time=start_time,
                end_time=end_time,
                keyword=keyword,
            )
        ]
        records.sort(
            key=lambda record: (
                _datetime_sort_value(_record_hotspot_time(record)),
                str(record.get("post_id") or ""),
            ),
            reverse=True,
        )
        if any((source_platform, freshness_label, ad_fit_label, content_type, market_tag, risk_level, start_time, end_time, keyword)) and not records:
            continue
        runs.append(_merge_hotdata_run_state(row, records))
    runs.sort(
        key=lambda run: (
            _datetime_sort_value(_record_hotspot_time(run["records"][0]) if run["records"] else run.get("createdAt")),
            int(run.get("jobId") or 0),
        ),
        reverse=True,
    )
    return runs


def list_hotdata_jobs_page(
    *,
    page: int = 1,
    page_size: int = 10,
    source_platform: str | None = None,
    freshness_label: str | None = None,
    ad_fit_label: str | None = None,
    content_type: str | None = None,
    market_tag: str | None = None,
    risk_level: str | None = None,
    start_time: str | None = None,
    end_time: str | None = None,
    keyword: str | None = None,
    sort_by: str | None = None,
    sort_order: str | None = None,
) -> dict[str, Any]:
    normalized_page = max(1, page)
    normalized_page_size = max(1, min(100, page_size))
    offset = (normalized_page - 1) * normalized_page_size
    where_clauses = ["j.is_deleted=0", "r.is_deleted=0", "j.job_type<>%s"]
    params: list[Any] = [SELECTION_JOB_TYPE]

    def json_text(path: str) -> str:
        return f"JSON_UNQUOTE(JSON_EXTRACT(r.record_json, '{path}'))"

    def numeric_suffix_expr(path: str) -> str:
        raw_expr = f"LOWER(REPLACE(REPLACE(COALESCE({json_text(path)}, ''), ',', ''), '+', ''))"
        return f"""(
            CAST({raw_expr} AS DECIMAL(18, 4)) *
            CASE
                WHEN {raw_expr} LIKE '%%m%%' THEN 1000000
                WHEN {raw_expr} LIKE '%%k%%' THEN 1000
                WHEN {raw_expr} LIKE '%%万%%' THEN 10000
                ELSE 1
            END
        )"""

    if keyword and keyword.strip():
        pattern = f"%{keyword.strip()}%"
        where_clauses.append(
            f"""(
                r.title LIKE %s OR
                r.source_content LIKE %s OR
                r.post_id LIKE %s OR
                JSON_UNQUOTE(JSON_EXTRACT(r.hotspot_cn_json, '$.title')) LIKE %s OR
                JSON_UNQUOTE(JSON_EXTRACT(r.hotspot_cn_json, '$.summary')) LIKE %s
            )"""
        )
        params.extend([pattern, pattern, pattern, pattern, pattern])

    if source_platform:
        normalized_source = source_platform.strip().lower()
        if normalized_source == "google":
            where_clauses.append(f"LOWER(COALESCE({json_text('$.source_platform')}, r.platform, '')) = 'google'")
        elif normalized_source == "x":
            where_clauses.append(f"LOWER(COALESCE({json_text('$.source_platform')}, r.platform, '')) IN ('x', 'twitter')")
        elif normalized_source == "facebook":
            where_clauses.append(f"LOWER(COALESCE({json_text('$.source_platform')}, r.platform, '')) = 'facebook'")
        elif normalized_source == "tiktok":
            where_clauses.append(
                f"""(
                    LOWER(r.source_type) = 'social' OR
                    LOWER(COALESCE({json_text('$.source_type')}, '')) = 'social' OR
                    LOWER(COALESCE({json_text('$.source_platform')}, r.platform, '')) IN ('tiktok', 'social')
                )"""
            )
        elif normalized_source in ("公开榜单", "公开榜单热点"):
            where_clauses.append(f"LOWER(COALESCE({json_text('$.source_type')}, r.source_type, '')) = 'ai_public'")
        elif normalized_source in ("新闻", "新闻热点"):
            where_clauses.append(f"LOWER(COALESCE({json_text('$.source_type')}, r.source_type, '')) = 'news'")
        else:
            where_clauses.append(f"LOWER(COALESCE({json_text('$.source_platform')}, r.platform, j.job_type, '')) = %s")
            params.append(normalized_source)

    if freshness_label:
        where_clauses.append(f"COALESCE({json_text('$.freshness_label')}, '上升中') = %s")
        params.append(freshness_label)

    if ad_fit_label:
        risk_expr = f"LOWER(COALESCE({json_text('$.risk_level')}, 'low'))"
        where_clauses.append(
            f"""COALESCE(
                {json_text('$.ad_fit_label')},
                CASE
                    WHEN {risk_expr} = 'high' THEN '不建议'
                    WHEN {risk_expr} = 'medium' THEN '谨慎'
                    ELSE '推荐'
                END
            ) = %s"""
        )
        params.append(ad_fit_label)

    if content_type:
        values = content_type_filter_values(content_type) or (content_type,)
        placeholders = ", ".join(["%s"] * len(values))
        where_clauses.append(f"COALESCE({json_text('$.content_type')}, '其他') IN ({placeholders})")
        params.extend(values)

    if market_tag:
        market_expr = f"LOWER(COALESCE({json_text('$.market_tag')}, {json_text('$.market')}, {json_text('$.ad_material_elements.market')}, r.market, j.market, ''))"
        where_clauses.append(
            f"""(
                CASE
                    WHEN {market_expr} IN ('id', 'ina') THEN 'INA'
                    ELSE UPPER({market_expr})
                END
            ) = %s"""
        )
        params.append(market_tag)

    if risk_level:
        where_clauses.append(f"LOWER(COALESCE({json_text('$.risk_level')}, 'low')) = %s")
        params.append(risk_level.strip().lower())

    if start_time:
        start_dt = _parse_datetime_value(start_time)
        where_clauses.append("COALESCE(r.published_at, r.created_at, j.created_at) >= %s")
        params.append(start_dt or start_time)

    if end_time:
        end_dt = _parse_datetime_value(end_time)
        where_clauses.append("COALESCE(r.published_at, r.created_at, j.created_at) <= %s")
        params.append(end_dt or end_time)

    where_sql = " AND ".join(where_clauses)
    normalized_sort_by = (sort_by or "").strip().lower()
    normalized_sort_order = (sort_order or "desc").strip().lower()
    direction = "ASC" if normalized_sort_order in ("asc", "ascend") else "DESC"
    default_order_sql = "r.created_at DESC, j.created_at DESC, j.id DESC, r.post_id DESC"
    order_sql = default_order_sql
    if normalized_sort_by in ("search_volume", "google_approx_traffic", "approx_traffic"):
        search_volume_expr = numeric_suffix_expr("$.source_metadata.approx_traffic")
        order_sql = f"{search_volume_expr} {direction}, {default_order_sql}"
    elif normalized_sort_by in ("hotspot_time", "published_at", "time"):
        hotspot_time_expr = "COALESCE(r.published_at, r.created_at, j.created_at)"
        order_sql = f"{hotspot_time_expr} {direction}, j.id DESC, r.post_id DESC"

    with connect_mysql() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT COUNT(*) AS total
                FROM hot_material_hotdata_record r
                JOIN hot_material_hotdata_job j ON j.id = r.job_id
                WHERE {where_sql}
                """,
                tuple(params),
            )
            total = int((cursor.fetchone() or {}).get("total") or 0)
            cursor.execute(
                f"""
                SELECT
                    j.id, j.job_type, j.market, j.topic, j.output_path, j.item_count,
                    j.news_count, j.social_count, j.warnings_json, j.created_at, j.ui_state_json,
                    r.record_json
                FROM hot_material_hotdata_record r
                JOIN hot_material_hotdata_job j ON j.id = r.job_id
                WHERE {where_sql}
                ORDER BY {order_sql}
                LIMIT %s OFFSET %s
                """,
                tuple([*params, normalized_page_size, offset]),
            )
            rows = cursor.fetchall()

    grouped: dict[int, tuple[dict[str, Any], list[dict[str, Any]]]] = {}
    for row in rows:
        job_id = int(row["id"])
        record_value = row.get("record_json")
        record = json.loads(record_value) if isinstance(record_value, str) else record_value
        if not isinstance(record, dict):
            continue
        if job_id not in grouped:
            grouped[job_id] = (row, [])
        grouped[job_id][1].append(record)

    return {
        "items": [_merge_hotdata_run_state(row, records) for row, records in grouped.values()],
        "total": total,
        "page": normalized_page,
        "pageSize": normalized_page_size,
    }


def get_latest_hotdata_job() -> dict[str, Any] | None:
    runs = list_recent_hotdata_jobs(limit=1)
    return runs[0] if runs else None


def get_hotdata_job(job_id: int) -> dict[str, Any] | None:
    with connect_mysql() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT id, job_type, market, topic, output_path, item_count, news_count, social_count, warnings_json, created_at, ui_state_json
                FROM hot_material_hotdata_job
                WHERE id=%s AND is_deleted=0
                LIMIT 1
                """,
                (job_id,),
            )
            row = cursor.fetchone()
    if not row:
        return None
    records = get_hotdata_records_by_job(job_id)
    return _merge_hotdata_run_state(row, records)


def get_latest_prompt_run() -> dict[str, Any] | None:
    with connect_mysql() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT id, market, input_ref, output_path, created_at
                , ui_state_json
                FROM hot_material_prompt_job
                WHERE is_deleted=0
                ORDER BY created_at DESC, id DESC
                LIMIT 1
                """
            )
            row = cursor.fetchone()

    if not row:
        return None

    ui_state = _json_load(row.get("ui_state_json"), {})
    if not isinstance(ui_state, dict):
        ui_state = {}
    return {
        "jobId": int(row["id"]),
        "createdAt": row["created_at"].isoformat() if row.get("created_at") else "",
        "market": row["market"],
        "inputRef": row.get("input_ref"),
        "outputPath": row["output_path"],
        "prompts": get_prompt_records_by_job(int(row["id"])),
        "selectedPromptIndices": ui_state.get("selectedPromptIndices") or [],
    }


def _sync_prompt_job_after_record_delete(prompt_job_id: int) -> None:
    with connect_mysql() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT id
                FROM hot_material_prompt_record
                WHERE prompt_job_id=%s AND is_deleted=0
                ORDER BY id ASC
                """,
                (prompt_job_id,),
            )
            remaining_prompt_rows = cursor.fetchall()
            remaining_prompt_count = len(remaining_prompt_rows)
            if remaining_prompt_count <= 0:
                cursor.execute(
                    """
                    DELETE FROM hot_material_asset_record
                    WHERE asset_job_id IN (
                        SELECT id FROM hot_material_asset_job WHERE prompt_job_id=%s
                    )
                    """,
                    (prompt_job_id,),
                )
                cursor.execute(
                    "DELETE FROM hot_material_asset_job WHERE prompt_job_id=%s",
                    (prompt_job_id,),
                )
                cursor.execute(
                    "DELETE FROM hot_material_prompt_job WHERE id=%s",
                    (prompt_job_id,),
                )
            else:
                ui_state = {"selectedPromptIndices": []}
                cursor.execute(
                    """
                    UPDATE hot_material_prompt_job
                    SET prompt_count=%s, ui_state_json=CAST(%s AS JSON), updated_by=%s, version=version+1
                    WHERE id=%s AND is_deleted=0
                    """,
                    (
                        remaining_prompt_count,
                        _json_default(ui_state),
                        SYSTEM_ACTOR,
                        prompt_job_id,
                    ),
                )
        connection.commit()


def _sync_hotdata_job_after_record_delete(job_id: int, deleted_post_ids: list[str]) -> None:
    remaining_records = get_hotdata_records_by_job(job_id)
    news_count = 0
    social_count = 0
    for record in remaining_records:
        source_type = str(record.get("source_type") or "").strip().lower()
        if source_type == "news":
            news_count += 1
        elif source_type == "social":
            social_count += 1

    with connect_mysql() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT ui_state_json FROM hot_material_hotdata_job WHERE id=%s AND is_deleted=0",
                (job_id,),
            )
            row = cursor.fetchone() or {}
            ui_state = _json_load(row.get("ui_state_json"), {})
            if not isinstance(ui_state, dict):
                ui_state = {}
            deleted_set = set(deleted_post_ids)
            selected_post_ids = [
                str(post_id)
                for post_id in (ui_state.get("selectedPostIds") or [])
                if str(post_id) not in deleted_set
            ]
            active_post_id = str(ui_state.get("activePostId") or "").strip() or None
            if active_post_id in deleted_set:
                active_post_id = None
            ui_state["selectedPostIds"] = selected_post_ids
            ui_state["activePostId"] = active_post_id
            cursor.execute(
                """
                UPDATE hot_material_hotdata_job
                SET item_count=%s, news_count=%s, social_count=%s,
                    ui_state_json=CAST(%s AS JSON), updated_by=%s, version=version+1
                WHERE id=%s AND is_deleted=0
                """,
                (
                    len(remaining_records),
                    news_count,
                    social_count,
                    _json_default(ui_state),
                    SYSTEM_ACTOR,
                    job_id,
                ),
            )
        connection.commit()


def hard_delete_hotdata_records(job_id: int, post_ids: list[str]) -> dict[str, Any]:
    normalized_post_ids = list(dict.fromkeys(str(post_id).strip() for post_id in post_ids if str(post_id).strip()))
    if not normalized_post_ids:
        return {"deletedPostIds": [], "deletedCount": 0}

    deleted_post_ids: list[str] = []
    affected_prompt_job_ids: list[int] = []

    with connect_mysql() as connection:
        with connection.cursor() as cursor:
            placeholders = ", ".join(["%s"] * len(normalized_post_ids))
            cursor.execute(
                f"""
                SELECT id, post_id
                FROM hot_material_hotdata_record
                WHERE job_id=%s AND is_deleted=0 AND post_id IN ({placeholders})
                """,
                (job_id, *normalized_post_ids),
            )
            hotdata_rows = cursor.fetchall()
            if not hotdata_rows:
                return {"deletedPostIds": [], "deletedCount": 0}

            hotdata_record_ids = [int(row["id"]) for row in hotdata_rows if row.get("id") is not None]
            deleted_post_ids = [str(row["post_id"]) for row in hotdata_rows if row.get("post_id") is not None]

            prompt_job_ref = make_hotdata_job_ref(job_id)
            prompt_placeholders = ", ".join(["%s"] * len(hotdata_record_ids))
            cursor.execute(
                f"""
                SELECT DISTINCT pr.prompt_job_id
                FROM hot_material_prompt_record pr
                JOIN hot_material_prompt_job pj ON pj.id = pr.prompt_job_id
                WHERE pr.is_deleted=0
                  AND pj.is_deleted=0
                  AND pj.input_ref=%s
                  AND (
                    pr.hotdata_record_id IN ({prompt_placeholders})
                    OR pr.post_id IN ({placeholders})
                  )
                """,
                (prompt_job_ref, *hotdata_record_ids, *deleted_post_ids),
            )
            affected_prompt_job_ids = [
                int(row["prompt_job_id"])
                for row in cursor.fetchall()
                if row.get("prompt_job_id") is not None
            ]

            if affected_prompt_job_ids:
                prompt_job_placeholders = ", ".join(["%s"] * len(affected_prompt_job_ids))
                cursor.execute(
                    f"""
                    SELECT id
                    FROM hot_material_prompt_record
                    WHERE is_deleted=0
                      AND prompt_job_id IN ({prompt_job_placeholders})
                      AND (
                        hotdata_record_id IN ({prompt_placeholders})
                        OR post_id IN ({placeholders})
                      )
                    """,
                    (*affected_prompt_job_ids, *hotdata_record_ids, *deleted_post_ids),
                )
                prompt_record_ids = [
                    int(row["id"])
                    for row in cursor.fetchall()
                    if row.get("id") is not None
                ]
                if prompt_record_ids:
                    prompt_record_placeholders = ", ".join(["%s"] * len(prompt_record_ids))
                    cursor.execute(
                        f"DELETE FROM hot_material_asset_record WHERE prompt_record_id IN ({prompt_record_placeholders})",
                        tuple(prompt_record_ids),
                    )
                    cursor.execute(
                        f"DELETE FROM hot_material_prompt_record WHERE id IN ({prompt_record_placeholders})",
                        tuple(prompt_record_ids),
                    )

            if hotdata_record_ids:
                hotdata_record_placeholders = ", ".join(["%s"] * len(hotdata_record_ids))
                cursor.execute(
                    f"DELETE FROM hot_material_ad_element_record WHERE hotdata_record_id IN ({hotdata_record_placeholders})",
                    tuple(hotdata_record_ids),
                )
                cursor.execute(
                    f"DELETE FROM hot_material_hotdata_record WHERE id IN ({hotdata_record_placeholders})",
                    tuple(hotdata_record_ids),
                )
        connection.commit()

    for prompt_job_id in affected_prompt_job_ids:
        _sync_prompt_job_after_record_delete(prompt_job_id)
    _sync_hotdata_job_after_record_delete(job_id, deleted_post_ids)
    return {
        "deletedPostIds": deleted_post_ids,
        "deletedCount": len(deleted_post_ids),
    }


def update_hotdata_job_ui_state(
    job_id: int,
    *,
    selected_post_ids: list[str] | None = None,
    active_post_id: str | None = None,
) -> dict[str, Any]:
    with connect_mysql() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT ui_state_json FROM hot_material_hotdata_job WHERE id=%s AND is_deleted=0",
                (job_id,),
            )
            row = cursor.fetchone() or {}
            ui_state = _json_load(row.get("ui_state_json"), {})
            if not isinstance(ui_state, dict):
                ui_state = {}
            if selected_post_ids is not None:
                ui_state["selectedPostIds"] = selected_post_ids
            if active_post_id is not None:
                ui_state["activePostId"] = active_post_id
            cursor.execute(
                "UPDATE hot_material_hotdata_job SET ui_state_json=CAST(%s AS JSON), updated_by=%s, version=version+1 WHERE id=%s AND is_deleted=0",
                (_json_default(ui_state), SYSTEM_ACTOR, job_id),
            )
        connection.commit()
    return ui_state


def update_hotdata_job_enrichment_task(
    job_id: int,
    *,
    status: str,
    warnings: list[str] | None = None,
    error: str | None = None,
) -> dict[str, Any]:
    timestamp = datetime.now(timezone.utc).isoformat()
    with connect_mysql() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT ui_state_json FROM hot_material_hotdata_job WHERE id=%s AND is_deleted=0",
                (job_id,),
            )
            row = cursor.fetchone() or {}
            ui_state = _json_load(row.get("ui_state_json"), {})
            if not isinstance(ui_state, dict):
                ui_state = {}
            task = ui_state.get("enrichmentTask")
            if not isinstance(task, dict):
                task = {}
            task["status"] = status
            if status == "queued":
                task["queuedAt"] = timestamp
                task.pop("startedAt", None)
                task.pop("finishedAt", None)
                task.pop("error", None)
                task["warnings"] = []
            elif status == "running":
                task["startedAt"] = timestamp
                task.pop("finishedAt", None)
                task.pop("error", None)
            elif status in {"completed", "failed"}:
                task["finishedAt"] = timestamp
            if warnings is not None:
                task["warnings"] = warnings
            if error is not None:
                task["error"] = error
            ui_state["enrichmentTask"] = task
            cursor.execute(
                "UPDATE hot_material_hotdata_job SET ui_state_json=CAST(%s AS JSON), updated_by=%s, version=version+1 WHERE id=%s AND is_deleted=0",
                (_json_default(ui_state), SYSTEM_ACTOR, job_id),
            )
        connection.commit()
    return task


def update_prompt_job_ui_state(
    job_id: int,
    *,
    selected_prompt_indices: list[int] | None = None,
) -> dict[str, Any]:
    with connect_mysql() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT ui_state_json FROM hot_material_prompt_job WHERE id=%s AND is_deleted=0",
                (job_id,),
            )
            row = cursor.fetchone() or {}
            ui_state = _json_load(row.get("ui_state_json"), {})
            if not isinstance(ui_state, dict):
                ui_state = {}
            if selected_prompt_indices is not None:
                ui_state["selectedPromptIndices"] = selected_prompt_indices
            cursor.execute(
                "UPDATE hot_material_prompt_job SET ui_state_json=CAST(%s AS JSON), updated_by=%s, version=version+1 WHERE id=%s AND is_deleted=0",
                (_json_default(ui_state), SYSTEM_ACTOR, job_id),
            )
        connection.commit()
    return ui_state


def update_hotdata_record_statuses(
    job_id: int,
    *,
    selected_post_ids: list[str] | None = None,
    active_post_id: str | None = None,
    explicit_status_by_post_id: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    records = get_hotdata_records_by_job(job_id)
    selected_set = set(selected_post_ids or [])
    status_overrides = explicit_status_by_post_id or {}
    for record in records:
        post_id = str(record.get("post_id") or "")
        current_status = str(record.get("production_status") or "").strip()
        if post_id in status_overrides:
            record["production_status"] = status_overrides[post_id]
        elif selected_post_ids is not None:
            if post_id in selected_set and current_status in {"", "pending", "elements_generated", "selected"}:
                record["production_status"] = "selected"
            elif post_id not in selected_set and current_status == "selected":
                record["production_status"] = _default_production_status(record)

    with connect_mysql() as connection:
        with connection.cursor() as cursor:
            for record in records:
                post_id = str(record.get("post_id") or "")
                cursor.execute(
                    """
                    UPDATE hot_material_hotdata_record
                    SET record_json=CAST(%s AS JSON), hotspot_cn_json=CAST(%s AS JSON), creative_reference_json=CAST(%s AS JSON),
                        updated_by=%s, version=version+1
                    WHERE job_id=%s AND post_id=%s AND is_deleted=0
                    """,
                    (
                        _json_default(record),
                        _json_default(record.get("hotspot_cn") or {}),
                        _json_default(record.get("creative_reference_elements") or {}),
                        SYSTEM_ACTOR,
                        job_id,
                        post_id,
                    ),
                )
        connection.commit()

    update_hotdata_job_ui_state(job_id, selected_post_ids=selected_post_ids, active_post_id=active_post_id)
    return records


def resolve_hotdata_records(input_ref: str) -> list[dict[str, Any]] | None:
    matched = DB_HOTDATA_REF_RE.match((input_ref or "").strip())
    if not matched:
        return None
    return get_hotdata_records_by_job(int(matched.group("job_id")))


def resolve_prompt_records(input_ref: str) -> list[dict[str, Any]] | None:
    matched = DB_PROMPT_REF_RE.match((input_ref or "").strip())
    if not matched:
        return None
    return get_prompt_records_by_job(int(matched.group("job_id")))
