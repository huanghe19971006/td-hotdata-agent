from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING, Any, Iterable

from core.analysis.schema import safe_json_parse

if TYPE_CHECKING:
    from core.analysis.llm.base import LlmClient
else:
    LlmClient = Any

logger = logging.getLogger(__name__)

HOTDATA_TRANSLATION_MAX_SOURCE_CHARS = 900
HOTDATA_TRANSLATION_MAX_RECORDS_PER_BATCH = 30
AD_ELEMENT_FIELDS = (
    "hot_keyword",
    "context",
    "emotion",
    "target_group",
    "demand_type",
    "pain_point",
    "hot_time_window",
    "language_tone",
    "convert_incentive",
    "content_form",
    "user_budget_level",
    "taboo_keyword",
    "spread_motivation",
)


def _text(value: Any, default: str = "") -> str:
    if value is None:
        return default
    if isinstance(value, str):
        return value.strip() or default
    return str(value)


def _truncate(value: Any, limit: int = HOTDATA_TRANSLATION_MAX_SOURCE_CHARS) -> str:
    text = _text(value)
    if len(text) <= limit:
        return text
    return f"{text[:limit]}..."


def _record_title(record: dict[str, Any]) -> str:
    return _text(record.get("title") or record.get("source_content") or record.get("post_id"))


def _compact_ad_elements(record: dict[str, Any]) -> dict[str, Any]:
    elements = record.get("ad_material_elements")
    if not isinstance(elements, dict):
        elements = {}
    return {
        "post_id": _text(record.get("post_id"), "unknown"),
        "title": _record_title(record),
        "source_content": _truncate(record.get("source_content")),
        "ad_material_elements": {
            field: _text(elements.get(field))
            for field in AD_ELEMENT_FIELDS
        },
    }


def _build_elements_system_prompt(market: str) -> str:
    return (
        "你是广告要素中文翻译助手。"
        "你的任务是把结构化广告要素翻成简洁自然的中文。"
        "必须只输出 JSON 对象，不要 Markdown，不要解释，不要代码块。"
        "不要扩写，不要新增字段。"
        f"市场代码：{market}。"
    )


def _build_elements_user_prompt(record: dict[str, Any]) -> str:
    fields_json = json.dumps(list(AD_ELEMENT_FIELDS), ensure_ascii=False)
    record_json = json.dumps(record, ensure_ascii=False, indent=2)
    return f"""
请把 input_record 里的 ad_material_elements 翻译成中文，输出结构必须与 schema 一致。

输出 JSON Schema：
{{
  "post_id": "必须与输入 post_id 完全一致",
  "ad_material_elements_cn": {{
    "hot_keyword": "中文主题",
    "context": "中文背景",
    "emotion": "中文情绪",
    "target_group": "中文目标人群",
    "demand_type": "中文信贷需求",
    "pain_point": "中文痛点",
    "hot_time_window": "中文营销时间窗口",
    "language_tone": "中文文案语气",
    "convert_incentive": "中文转化刺激点",
    "content_form": "中文内容形式",
    "user_budget_level": "中文预算层级",
    "taboo_keyword": "中文合规避雷",
    "spread_motivation": "中文传播动机"
  }}
}}

要求：
- 只翻译字段值，不要新增解释。
- 保持字段完整，字段必须包含：{fields_json}
- 品牌名、App 名、机构名可保留英文。
- 如果原值已是中文，直接整理得更通顺。
- 如果某字段为空，输出空字符串。

input_record:
{record_json}
""".strip()


def _parse_ad_elements(response_text: str) -> dict[str, Any]:
    parsed = safe_json_parse(response_text)
    return parsed if isinstance(parsed, dict) else {}


def _apply_ad_elements_fallback(record: dict[str, Any]) -> None:
    elements = record.get("ad_material_elements")
    if not isinstance(elements, dict):
        return
    record["ad_material_elements_cn"] = {
        field: _text(elements.get(field))
        for field in AD_ELEMENT_FIELDS
    }


def _call_ad_elements_model(
    llm_client: LlmClient,
    market: str,
    record: dict[str, Any],
) -> dict[str, Any]:
    prompts = [
        _build_elements_user_prompt(record),
        (
            "上一次你的输出不是合法 JSON。"
            "这一次只允许输出一个完整 JSON 对象，字段必须是 post_id 和 ad_material_elements_cn。\n\n"
            + _build_elements_user_prompt(record)
        ),
    ]

    last_error: Exception | None = None
    for prompt in prompts:
        response_text = llm_client.chat(
            prompt,
            temperature=0.2,
            top_p=0.8,
            top_k=40,
            max_output_tokens=1536,
            system_prompt=_build_elements_system_prompt(market),
            response_mime_type="application/json",
        )
        try:
            return _parse_ad_elements(response_text)
        except Exception as exc:
            last_error = exc
            logger.warning(
                "Ad elements Chinese parsing failed. post_id=%s response_preview=%s error=%s",
                _text(record.get("post_id")),
                (response_text or "")[:300],
                exc,
            )
    raise ValueError(str(last_error or "Ad elements translation returned invalid JSON"))


def _resolve_llm_client(client: LlmClient | None) -> LlmClient:
    if client is not None:
        return client
    from core.gemini_client import GeminiClient

    return GeminiClient()


def enrich_ad_material_elements_chinese(
    records: Iterable[dict[str, Any]],
    market: str = "ph",
    client: LlmClient | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    enriched_records = [dict(record) for record in records]
    if not enriched_records:
        return enriched_records, []

    limited_records = enriched_records[:HOTDATA_TRANSLATION_MAX_RECORDS_PER_BATCH]
    llm_client = _resolve_llm_client(client)
    warnings: list[str] = []

    for record in limited_records:
        if record.get("ad_material_elements"):
            try:
                translated = _call_ad_elements_model(
                    llm_client,
                    market,
                    _compact_ad_elements(record),
                )
                translated_elements = translated.get("ad_material_elements_cn")
                if isinstance(translated_elements, dict):
                    record["ad_material_elements_cn"] = {
                        field: _text(translated_elements.get(field))
                        for field in AD_ELEMENT_FIELDS
                    }
                else:
                    _apply_ad_elements_fallback(record)
            except Exception as exc:
                warnings.append(
                    f"ad elements Chinese translation failed for post_id={_text(record.get('post_id'))}: {exc}"
                )
                _apply_ad_elements_fallback(record)

    if len(enriched_records) > len(limited_records):
        warnings.append(
            "Ad material elements Chinese enrichment only applied to first "
            f"{len(limited_records)} records to control model cost."
        )

    return enriched_records, warnings
