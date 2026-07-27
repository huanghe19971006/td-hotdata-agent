from __future__ import annotations

import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import TYPE_CHECKING, Any, Iterable

from core.analysis.schema import safe_json_parse
from core.workflows.content_types import CONTENT_TYPE_OPTIONS, normalize_content_type
from core.workflows.enrichment_policy import should_ground_hotspot_record

if TYPE_CHECKING:
    from core.analysis.llm.base import LlmClient
else:
    LlmClient = Any

logger = logging.getLogger(__name__)

HOTSPOT_ENRICHMENT_MAX_RECORDS = 30
HOTSPOT_ENRICHMENT_BATCH_SIZE = 5
HOTSPOT_ENRICHMENT_GROUNDED_MAX_WORKERS = 3
HOTSPOT_ENRICHMENT_MAX_SOURCE_CHARS = 900
CJK_RE = re.compile(r"[\u3400-\u9fff]")


def _text(value: Any, default: str = "") -> str:
    if value is None:
        return default
    if isinstance(value, str):
        return value.strip() or default
    return str(value)


def _contains_cjk(value: Any) -> bool:
    return bool(CJK_RE.search(_text(value)))


def _truncate(value: Any, limit: int = HOTSPOT_ENRICHMENT_MAX_SOURCE_CHARS) -> str:
    text = _text(value)
    if len(text) <= limit:
        return text
    return f"{text[:limit]}..."


def _truncate_summary(value: Any, limit: int = 120) -> str:
    text = _text(value)
    if len(text) <= limit:
        return text
    return f"{text[:limit]}..."


def _record_title(record: dict[str, Any]) -> str:
    return _text(record.get("title") or record.get("source_content") or record.get("post_id"))


def _source_metadata(record: dict[str, Any]) -> dict[str, Any]:
    value = record.get("source_metadata")
    return value if isinstance(value, dict) else {}


def _source_evidence(record: dict[str, Any]) -> str:
    metadata = _source_metadata(record)
    ai_public_metadata = record.get("ai_public_metadata")
    ai_public_source = {}
    if isinstance(ai_public_metadata, dict):
        source = ai_public_metadata.get("source")
        if isinstance(source, dict):
            ai_public_source = source
    return _text(
        record.get("source_evidence")
        or metadata.get("source_evidence")
        or metadata.get("supplemental_source_evidence")
        or ai_public_source.get("evidence")
    )


def _source_url(record: dict[str, Any]) -> str:
    metadata = _source_metadata(record)
    return _text(
        record.get("source_url")
        or record.get("url")
        or metadata.get("source_url")
        or metadata.get("supplemental_source_url")
    )


def _platform(record: dict[str, Any]) -> str:
    return _text(record.get("source_platform") or record.get("platform")).lower()


def _compact_record(record: dict[str, Any]) -> dict[str, Any]:
    metadata = _source_metadata(record)
    return {
        "post_id": _text(record.get("post_id"), "unknown"),
        "platform": _platform(record),
        "source": _text(record.get("source_name") or metadata.get("source_name") or record.get("source_platform")),
        "category": _text(record.get("category")),
        "url": _source_url(record),
        "date_posted": _text(record.get("date_posted")),
        "title": _record_title(record),
        "summary": _truncate(record.get("summary")),
        "source_content": _truncate(record.get("source_content")),
        "source_evidence": _truncate(_source_evidence(record)),
        "ranking_source_rank": metadata.get("ranking_source_rank"),
        "tweet_count": metadata.get("tweet_count"),
        "view_count": metadata.get("view_count"),
        "publish_count": metadata.get("publish_count"),
        "posts": metadata.get("posts"),
        "views": metadata.get("views"),
        "row_categories_cn": metadata.get("row_categories_cn"),
        "existing_content_type": _text(record.get("content_type")),
        "discovery_method": _text(metadata.get("discovery_method")),
        "hot_score": record.get("hot_score"),
    }


def _build_system_prompt(market: str, *, grounded: bool) -> str:
    if grounded:
        return (
            "你是热点情报增强编辑。你可以使用 Google Search grounding 补充公开网页证据，"
            "然后把热点整理成中文。必须只输出 JSON 对象，不要 Markdown，不要解释，不要代码块。"
            "不要编造事实；证据不足时要保守表达。"
            f"市场代码：{market}。"
        )
    return (
        "你是热点内容中文编辑。你的任务是基于输入字段把热点整理成中文，"
        "并从固定枚举中选择内容类型。必须只输出 JSON 对象，不要 Markdown，不要解释，不要代码块。"
        f"市场代码：{market}。"
    )


def _build_user_prompt(records: list[dict[str, Any]], *, grounded: bool) -> str:
    records_json = json.dumps(records, ensure_ascii=False, indent=2)
    content_types = "、".join(CONTENT_TYPE_OPTIONS)
    grounding_rules = (
        """
- 对 platform 为 x、facebook 或证据不足的记录，请使用公开网页证据补强 source 字段。
- source.url 必须是公开网页地址；找不到可靠来源时保留输入 url 或输出空字符串。
- source.evidence 用中文概括公开证据，不能编造。
""".strip()
        if grounded
        else "- 不要联网补充新事实，只基于 input_records 整理。"
    )
    return f"""
请统一完成热点增强，输出结构必须与 schema 一致。

输出 JSON Schema：
{{
  "items": [
    {{
      "post_id": "必须与输入 post_id 完全一致",
      "hotspot_cn": {{
        "title": "中文热点标题，18-36字，直白清晰",
        "summary": "中文摘要，1-2句，说明发生了什么",
        "hot_reason": "一句话说明为什么值得关注"
      }},
      "content_type": "必须从允许枚举中选择一个",
      "source": {{
        "name": "来源名称，可为空",
        "publisher": "发布方，可为空",
        "url": "证据或原文链接，可为空",
        "evidence": "中文证据摘要，可为空",
        "confidence": 0.0
      }}
    }}
  ]
}}

要求：
- items 数量必须等于 input_records 数量。
- 每条 item 只输出 post_id、hotspot_cn、content_type、source，不要输出其他字段。
- content_type 必须且只能从这些枚举中选择一个：{content_types}。
- 判断 content_type 时优先参考 category、row_categories_cn、source_content、summary、source_evidence 和 title；不要创造新类型。
- 如果输入已经是中文，就直接整理成更通顺的中文标题和摘要。
- 如果输入是英文、Taglish、西语、乌尔都语、泰语或印尼语，请转成自然中文。
- 如果信息不足，不要编造数字或细节。
- 标题优先写“事件本身”，不要只把榜单结果直译成“登上热搜榜首/排名第一”。
- 摘要优先写“发生了什么 + 为什么会热”，热度名次、推文量、播放量、帖子数等信号放在后半句补充。
- 可以保留必要的品牌名、人名、机构名、平台名英文。
{grounding_rules}

input_records:
{records_json}
""".strip()


def _parse_items(response_text: str) -> list[dict[str, Any]]:
    parsed = safe_json_parse(response_text)
    items = parsed.get("items")
    if not isinstance(items, list):
        raise ValueError("Hotspot enrichment response missing items list")
    return [item for item in items if isinstance(item, dict)]


def _resolve_llm_client(client: LlmClient | None) -> LlmClient:
    if client is not None:
        return client
    from core.gemini_client import GeminiClient

    return GeminiClient()


def _call_model(
    llm_client: LlmClient,
    market: str,
    records: list[dict[str, Any]],
    *,
    grounded: bool,
    max_output_tokens: int,
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    prompt = _build_user_prompt(records, grounded=grounded)
    retry_prompt = (
        "上一次你的输出不是合法 JSON，或被截断了。这一次只允许输出一个完整 JSON 对象，"
        '顶层必须是 {"items":[...]}，不要 Markdown，不要解释，不要省略括号。\n\n'
        + prompt
    )
    sources: list[dict[str, str]] = []
    last_error: Exception | None = None
    for current_prompt in (prompt, retry_prompt):
        if grounded:
            response_text, sources = llm_client.grounded_search(
                current_prompt,
                temperature=0.2,
                max_output_tokens=max_output_tokens,
                system_prompt=_build_system_prompt(market, grounded=True),
                response_mime_type=None,
            )
        else:
            response_text = llm_client.chat(
                current_prompt,
                temperature=0.2,
                top_p=0.8,
                top_k=40,
                max_output_tokens=max_output_tokens,
                system_prompt=_build_system_prompt(market, grounded=False),
                response_mime_type="application/json",
            )
        try:
            return _parse_items(response_text), sources
        except Exception as exc:
            last_error = exc
            logger.warning(
                "Hotspot enrichment JSON parsing failed. grounded=%s record_count=%s response_preview=%s error=%s",
                grounded,
                len(records),
                (response_text or "")[:300],
                exc,
            )
    raise ValueError(str(last_error or "Hotspot enrichment model returned invalid JSON"))


def _hotspot_cn_complete(record: dict[str, Any]) -> bool:
    hotspot_cn = record.get("hotspot_cn")
    if not isinstance(hotspot_cn, dict):
        return False
    return bool(_text(hotspot_cn.get("title")) and _text(hotspot_cn.get("summary")))


def _apply_existing_chinese_fallback(record: dict[str, Any]) -> bool:
    if _hotspot_cn_complete(record):
        return True

    title = _record_title(record)
    summary = _truncate_summary(record.get("source_content") or title)
    if not (_contains_cjk(title) or _contains_cjk(summary)):
        return False

    record["hotspot_cn"] = {
        "title": title,
        "summary": summary,
        "hot_reason": "原文已包含中文，已直接整理展示。",
    }
    return True


def _apply_generic_fallback(record: dict[str, Any]) -> None:
    if not record.get("content_type"):
        record["content_type"] = "其他"
    if _hotspot_cn_complete(record):
        return

    title = _record_title(record)
    source = _text(record.get("source_name") or record.get("source_platform"), "该来源")
    summary_source = _truncate_summary(record.get("source_content") or record.get("summary") or title)
    record["hotspot_cn"] = {
        "title": title if _contains_cjk(title) else (f"{source}热点：{title}" if title else f"{source}热点"),
        "summary": (
            summary_source
            if _contains_cjk(summary_source)
            else (f"原文热点摘要：{summary_source}" if summary_source else f"{source}热点暂无中文摘要")
        ),
        "hot_reason": "热点增强失败，当前展示的是保底摘要。",
    }
    record["hotspot_enrichment_fallback"] = True


def _merge_source_fields(record: dict[str, Any], source: dict[str, Any], grounding_sources: list[dict[str, str]]) -> None:
    if not isinstance(source, dict):
        source = {}
    first_grounding_source = next((item for item in grounding_sources if isinstance(item, dict) and item.get("url")), {})
    source_name = _text(source.get("name") or source.get("publisher") or first_grounding_source.get("title"))
    source_url = _text(source.get("url") or first_grounding_source.get("url"))
    evidence = _text(source.get("evidence"))
    confidence_raw = source.get("confidence")
    try:
        confidence = float(confidence_raw)
    except (TypeError, ValueError):
        confidence = 0.0

    metadata = dict(_source_metadata(record))
    if source_name:
        record["source_name"] = source_name
        metadata["source_name"] = source_name
    if source_url:
        record["source_url"] = source_url
        record["url"] = source_url
        metadata["source_url"] = source_url
    if evidence:
        record["source_evidence"] = evidence
        metadata["source_evidence"] = evidence
    if confidence:
        metadata["source_confidence"] = max(0.0, min(1.0, confidence))
    if grounding_sources:
        metadata["grounding_sources"] = grounding_sources
    record["source_metadata"] = metadata


def _apply_items(
    target_records: list[dict[str, Any]],
    source_items: list[dict[str, Any]],
    grounding_sources: list[dict[str, str]],
) -> None:
    item_by_post_id = {
        _text(item.get("post_id")): item
        for item in source_items
        if _text(item.get("post_id"))
    }
    for record in target_records:
        item = item_by_post_id.get(_text(record.get("post_id")))
        if not item:
            continue
        hotspot_cn = item.get("hotspot_cn")
        if isinstance(hotspot_cn, dict):
            record["hotspot_cn"] = {
                "title": _text(hotspot_cn.get("title")),
                "summary": _text(hotspot_cn.get("summary")),
                "hot_reason": _text(hotspot_cn.get("hot_reason")),
            }
        content_type = normalize_content_type(_text(item.get("content_type")), default="")
        record["content_type"] = content_type or "其他"
        source = item.get("source")
        if isinstance(source, dict) or grounding_sources:
            _merge_source_fields(record, source if isinstance(source, dict) else {}, grounding_sources)


def _enrich_single_grounded_record(
    record: dict[str, Any],
    *,
    market: str,
    llm_client: LlmClient,
    offset: int,
) -> list[str]:
    try:
        items, sources = _call_model(
            llm_client,
            market,
            [_compact_record(record)],
            grounded=True,
            max_output_tokens=2048,
        )
        _apply_items([record], items, sources)
        return []
    except Exception as exc:
        try:
            items, sources = _call_model(
                llm_client,
                market,
                [_compact_record(record)],
                grounded=False,
                max_output_tokens=3072,
            )
            _apply_items([record], items, sources)
            return [f"hotspot grounded enrichment fell back to llm_only at offset={offset}: {exc}"]
        except Exception as fallback_exc:
            logger.exception(
                "Hotspot grounded and llm_only enrichment failed. start=%s size=1",
                offset,
            )
            return [
                "hotspot grounded and llm_only enrichment failed "
                f"at offset={offset}: grounded={exc}; llm_only={fallback_exc}"
            ]


def _enrich_grounded_group_concurrently(
    records: list[dict[str, Any]],
    *,
    market: str,
    llm_client: LlmClient,
    warnings: list[str],
) -> None:
    max_workers = min(HOTSPOT_ENRICHMENT_GROUNDED_MAX_WORKERS, len(records))
    with ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="hotspot-grounded") as executor:
        future_by_offset = {
            executor.submit(
                _enrich_single_grounded_record,
                record,
                market=market,
                llm_client=llm_client,
                offset=offset,
            ): offset
            for offset, record in enumerate(records)
        }
        for future in as_completed(future_by_offset):
            offset = future_by_offset[future]
            try:
                warnings.extend(future.result())
            except Exception as exc:
                warnings.append(f"hotspot grounded enrichment failed at offset={offset}: {exc}")
                logger.exception("Hotspot grounded enrichment failed. offset=%s", offset)


def _enrich_group(
    records: list[dict[str, Any]],
    *,
    market: str,
    llm_client: LlmClient,
    grounded: bool,
    warnings: list[str],
) -> None:
    if not records:
        return
    if grounded:
        _enrich_grounded_group_concurrently(
            records,
            market=market,
            llm_client=llm_client,
            warnings=warnings,
        )
        return
    batch_size = HOTSPOT_ENRICHMENT_BATCH_SIZE
    max_output_tokens = 3072
    for start in range(0, len(records), batch_size):
        batch_records = records[start : start + batch_size]
        try:
            items, sources = _call_model(
                llm_client,
                market,
                [_compact_record(record) for record in batch_records],
                grounded=grounded,
                max_output_tokens=max_output_tokens,
            )
            _apply_items(batch_records, items, sources)
        except Exception as exc:
            if grounded:
                try:
                    items, sources = _call_model(
                        llm_client,
                        market,
                        [_compact_record(record) for record in batch_records],
                        grounded=False,
                        max_output_tokens=3072,
                    )
                    _apply_items(batch_records, items, sources)
                    warnings.append(
                        f"hotspot grounded enrichment fell back to llm_only at offset={start}: {exc}"
                    )
                    continue
                except Exception as fallback_exc:
                    warnings.append(
                        "hotspot grounded and llm_only enrichment failed "
                        f"at offset={start}: grounded={exc}; llm_only={fallback_exc}"
                    )
                    logger.exception(
                        "Hotspot grounded and llm_only enrichment failed. start=%s size=%s",
                        start,
                        len(batch_records),
                    )
                    continue
            if not grounded and len(batch_records) > 1:
                warnings.append(
                    f"hotspot llm_only batch failed at offset={start}; retrying single records: {exc}"
                )
                for record in batch_records:
                    try:
                        items, sources = _call_model(
                            llm_client,
                            market,
                            [_compact_record(record)],
                            grounded=False,
                            max_output_tokens=1536,
                        )
                        _apply_items([record], items, sources)
                    except Exception as single_exc:
                        warnings.append(
                            "hotspot llm_only single enrichment failed "
                            f"post_id={_text(record.get('post_id'))}: {single_exc}"
                        )
                        logger.exception(
                            "Hotspot llm_only single enrichment failed. post_id=%s",
                            _text(record.get("post_id")),
                        )
                continue
            warnings.append(
                f"hotspot unified enrichment failed at offset={start} grounded={grounded}: {exc}"
            )
            logger.exception(
                "Hotspot unified enrichment failed. start=%s size=%s grounded=%s",
                start,
                len(batch_records),
                grounded,
            )


def enrich_hotspot_records(
    records: Iterable[dict[str, Any]],
    market: str = "ph",
    client: LlmClient | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    enriched_records = [dict(record) for record in records]
    if not enriched_records:
        return enriched_records, []

    limited_records = enriched_records[:HOTSPOT_ENRICHMENT_MAX_RECORDS]
    for record in limited_records:
        record["hotspot_cn_status"] = "processing"
        record.setdefault("content_type", "其他")

    llm_client = _resolve_llm_client(client)
    warnings: list[str] = []
    grounded_records = [record for record in limited_records if should_ground_hotspot_record(record)]
    llm_only_records = [record for record in limited_records if not should_ground_hotspot_record(record)]

    _enrich_group(grounded_records, market=market, llm_client=llm_client, grounded=True, warnings=warnings)
    _enrich_group(llm_only_records, market=market, llm_client=llm_client, grounded=False, warnings=warnings)

    for record in limited_records:
        _apply_existing_chinese_fallback(record)
        _apply_generic_fallback(record)
        record["content_type"] = normalize_content_type(_text(record.get("content_type")), default="其他")
        record["hotspot_cn_status"] = (
            "failed" if record.get("hotspot_enrichment_fallback") else "completed" if record.get("hotspot_cn") else "failed"
        )

    if len(enriched_records) > len(limited_records):
        warnings.append(
            "Hotspot unified enrichment only applied to first "
            f"{len(limited_records)} records to control model cost."
        )

    return enriched_records, warnings
