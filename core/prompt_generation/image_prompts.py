import json
import logging
import random
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, NoReturn

from core.gemini_client import GeminiClient
from core.analysis.llm.base import LlmClient
from core.analysis.market_strategies import get_market_strategy
from core.analysis.schema import safe_json_parse

logger = logging.getLogger(__name__)

IMAGE_PROMPT_MIN_CHARS = 300
IMAGE_PROMPT_MAX_CHARS = 1800
IMAGE_PROMPT_TARGET_MAX_CHARS = 1400
IMAGE_PROMPT_MAX_OUTPUT_TOKENS = 4096
IMAGE_PROMPT_REWRITE_MAX_ATTEMPTS = 3
IMAGE_PROMPT_CHAT_MAX_ATTEMPTS = 3
IMAGE_PROMPT_CHAT_RETRY_BASE_SECONDS = 1.5
PROMPT_CHINESE_INFO_MAX_OUTPUT_TOKENS = 2048
IMAGE_PROMPT_DIMENSION_MAX_WORKERS = 5

IMAGE_PROMPT_DIMENSIONS: tuple[dict[str, str], ...] = (
    {
        "id": "male_person",
        "name": "图片包含男性人物",
        "instruction": (
            "The image must include one prominent male person whose age, clothing, expression, activity, "
            "and environment are derived from the ad material elements. Show him as a complete person with "
            "visible head, face, torso, and naturally connected arms/hands; do not show only one hand, a cropped "
            "body, detached hands, unrelated arms, partial body parts, or any extra people."
        ),
    },
    {
        "id": "female_person",
        "name": "图片包含女性人物",
        "instruction": (
            "The image must include one prominent female person whose age, clothing, expression, activity, "
            "and environment are derived from the ad material elements. Show her as a complete person with "
            "visible head, face, torso, and naturally connected arms/hands; do not show only one hand, a cropped "
            "body, detached hands, unrelated arms, partial body parts, or any extra people."
        ),
    },
    {
        "id": "no_person",
        "name": "图片中没有人物",
        "instruction": (
            "The image must contain no people, faces, hands, silhouettes, mascots, or human body parts; "
            "use objects, space, app UI, documents, household items, or contextual props derived from "
            "the ad material elements."
        ),
    },
    # {
    #     "id": "occupation_scene",
    #     "name": "图片包含素材要素相关的职业场景",
    #     "instruction": (
    #         "The image must show a realistic occupation or work scenario inferred from the ad material "
    #         "elements, with tools, uniforms, workspace details, and financial need cues connected to "
    #         "those elements."
    #     ),
    # },
    {
        "id": "family_watch_party_expense",
        "name": "家庭聚会看球赛需要的支出",
        "instruction": (
            "The image must show a realistic family or friends gathering to watch a football match, "
            "with spending needs such as food, drinks, decorations, streaming setup, seating, or shared "
            "celebration items clearly connected to the ad material elements and loan use case."
        ),
    },
    {
        "id": "vendor_stocking_goods",
        "name": "商贩备货",
        "instruction": (
            "The image must show a realistic small vendor or market seller preparing inventory, with "
            "goods, shelves, packages, delivery boxes, price tags, or storefront details connected to "
            "the ad material elements and short-term working-capital need."
        ),
    },
    # {
    #     "id": "creative_expression",
    #     "name": "根据素材要素进行创意表达",
    #     "instruction": (
    #         "The image must use a fresh but compliant creative visual metaphor based on the ad material "
    #         "elements, while keeping the loan benefit, conversion intent, and required copy easy to read."
    #     ),
    # },
)

COUNTRY_IMAGE_PROMPT_RULES: dict[str, dict[str, Any]] = {
    "Philippines": {
        "market_description": "Philippines",
        "risk_notice": (
            "Ang aktwal na credit limit at oras ng pagpapautang ay nakadepende sa kwalipikasyon "
            "ng bawat indibidwal at sa resulta ng pagsusuri."
        ),
        "business_elements": (
            {
                "name": "loan amount",
                "value": "PHP50,000",
                "overlay_text": "Maaaring hiramin: PHP50,000",
            },
            {
                "name": "repayment period",
                "value": "180 days",
                "overlay_text": "Panahon ng pagbabayad: 180 araw",
            },
            {
                "name": "daily interest rate",
                "value": "0.2%",
                "overlay_text": "Arawang interes: 0.2%",
            },
            {
                "name": "minimum repayment amount",
                "value": "PHP303",
                "overlay_text": "Pinakamababang bayad: PHP303",
            },
        ),
    },
    "Mexico": {
        "market_description": "Mexico",
        "risk_notice": (
            "El importe del crédito y el tiempo de deposito dependen de las calificaciones personales "
            "y del resultado de la evaluación."
        ),
        "business_elements": (
            {
                "name": "loan amount",
                "value": "MEX$30,000",
                "overlay_text": "Monto disponible: MEX$30,000",
            },
            {
                "name": "repayment period",
                "value": "91 days",
                "overlay_text": "Plazo de pago: 91 días",
            },
            {
                "name": "daily interest rate",
                "value": "0.09%",
                "overlay_text": "Tasa diaria: 0.09%",
            },
            {
                "name": "minimum repayment amount",
                "value": "MEX$265",
                "overlay_text": "Pago mínimo: MEX$265",
            },
        ),
    },
    "Pakistan": {
        "market_description": "Pakistan",
        "risk_notice": (
            "قرض کی حد اور رقم کی منتقلی کا وقت ہر فرد کی اہلیت اور حتمی جانچ کے نتیجے پر منحصر ہے۔"
        ),
        "business_elements": (
            {
                "name": "loan amount",
                "value": "PKR 250,000",
                "overlay_text": "دستیاب قرض: PKR 250,000",
            },
            {
                "name": "repayment period",
                "value": "180 days",
                "overlay_text": "ادائیگی کی مدت: 180 دن",
            },
            {
                "name": "daily interest rate",
                "value": "0.15%",
                "overlay_text": "یومیہ شرح: 0.15%",
            },
            {
                "name": "minimum repayment amount",
                "value": "PKR 1,650",
                "overlay_text": "کم از کم ادائیگی: PKR 1,650",
            },
        ),
    },
    "Thailand": {
        "market_description": "Thailand",
        "risk_notice": (
            "วงเงินที่อนุมัติและระยะเวลาโอนเงินขึ้นอยู่กับคุณสมบัติส่วนบุคคลและผลการพิจารณาขั้นสุดท้าย"
        ),
        "business_elements": (
            {
                "name": "loan amount",
                "value": "THB 80,000",
                "overlay_text": "วงเงินกู้สูงสุด: THB 80,000",
            },
            {
                "name": "repayment period",
                "value": "180 days",
                "overlay_text": "ระยะเวลาผ่อนชำระ: 180 วัน",
            },
            {
                "name": "daily interest rate",
                "value": "0.12%",
                "overlay_text": "อัตราดอกเบี้ยรายวัน: 0.12%",
            },
            {
                "name": "minimum repayment amount",
                "value": "THB 520",
                "overlay_text": "ยอดชำระขั้นต่ำ: THB 520",
            },
        ),
    },
    "Indonesia": {
        "market_description": "Indonesia",
        "risk_notice": (
            "Batas pinjaman dan waktu pencairan bergantung pada kualifikasi pribadi dan hasil penilaian akhir."
        ),
        "business_elements": (
            {
                "name": "loan amount",
                "value": "IDR 15,000,000",
                "overlay_text": "Pinjaman tersedia: IDR 15,000,000",
            },
            {
                "name": "repayment period",
                "value": "180 days",
                "overlay_text": "Jangka waktu cicilan: 180 hari",
            },
            {
                "name": "daily interest rate",
                "value": "0.14%",
                "overlay_text": "Bunga harian: 0.14%",
            },
            {
                "name": "minimum repayment amount",
                "value": "IDR 95,000",
                "overlay_text": "Pembayaran minimum: IDR 95,000",
            },
        ),
    },
}


def _text(value: Any, default: str = "unknown") -> str:
    if value is None:
        return default
    if isinstance(value, str):
        value = value.strip()
        return value or default
    return str(value)


def _is_transient_llm_error(exc: Exception) -> bool:
    exc_name = f"{type(exc).__module__}.{type(exc).__name__}".lower()
    message = str(exc).lower()
    transient_markers = (
        "serviceunavailable",
        "unavailable",
        "stream removed",
        "socket closed",
        "deadline exceeded",
        "temporarily unavailable",
        "connection reset",
        "connection aborted",
        "timeout",
        "503",
        "429",
    )
    return any(marker in exc_name or marker in message for marker in transient_markers)


def _chat_with_retries(
    client: LlmClient,
    user_message: str,
    *,
    purpose: str,
    temperature: float = 0.7,
    top_p: float = 0.8,
    top_k: int = 40,
    max_output_tokens: int = 2048,
    system_prompt: str | None = None,
) -> str:
    for attempt in range(1, IMAGE_PROMPT_CHAT_MAX_ATTEMPTS + 1):
        try:
            return client.chat(
                user_message,
                temperature=temperature,
                top_p=top_p,
                top_k=top_k,
                max_output_tokens=max_output_tokens,
                system_prompt=system_prompt,
                response_mime_type="application/json",
            )
        except Exception as exc:
            if attempt >= IMAGE_PROMPT_CHAT_MAX_ATTEMPTS or not _is_transient_llm_error(exc):
                raise
            delay = IMAGE_PROMPT_CHAT_RETRY_BASE_SECONDS * attempt + random.random()
            logger.warning(
                "Transient LLM error while %s; retrying. attempt=%s/%s delay=%.1fs error=%s",
                purpose,
                attempt,
                IMAGE_PROMPT_CHAT_MAX_ATTEMPTS,
                delay,
                exc,
            )
            time.sleep(delay)
    return ""


def _first_text(*values: Any, default: str = "") -> str:
    for value in values:
        text = _text(value, "").strip()
        if text and text.lower() != "unknown":
            return text
    return default


def _build_prompt_chinese_info_fallback(
    *,
    prompt: str,
    elements: dict[str, Any],
    image_dimension: dict[str, str] | None = None,
) -> dict[str, str]:
    market_code = _first_text(elements.get("market"), default="PH").upper()
    market_name_map = {
        "PH": "菲律宾",
        "MX": "墨西哥",
        "PK": "巴基斯坦",
        "TH": "泰国",
        "ID": "印尼",
    }
    market_name_cn = market_name_map.get(market_code, "目标市场")
    dimension_name = _first_text(
        image_dimension.get("name") if image_dimension else None,
        image_dimension.get("id") if image_dimension else None,
        default="图片素材",
    )
    hot_keyword = _first_text(
        elements.get("hot_keyword"),
        default=f"{market_name_cn}热点",
    )
    context = _first_text(elements.get("context"), default=f"围绕{hot_keyword}设计素材")
    target_group = _first_text(
        elements.get("target_group"),
        default=f"{market_name_cn}移动互联网用户",
    )
    pain_point = _first_text(
        elements.get("pain_point"),
        default="短期资金周转压力",
    )
    content_form = _first_text(elements.get("content_form"), default="社交媒体广告图")
    conversion = _first_text(elements.get("convert_incentive"), default="快速申请、费用透明")
    tone = _first_text(elements.get("language_tone"), default="亲和、务实、合规")
    taboo = _first_text(elements.get("taboo_keyword"), default="避免保证通过、无审核等误导表达")

    prompt_hint = _clean_model_prompt(prompt)[:220]
    editable_prompt = (
        f"画面围绕“{hot_keyword}”展开，采用“{dimension_name}”方向，场景参考：{context}。"
        f"目标人群是{target_group}，突出{pain_point}，用{content_form}表达现金贷的短期周转价值。"
        f"文案方向强调{conversion}，整体语气保持{tone}；合规上需避开：{taboo}。"
    )
    if prompt_hint:
        editable_prompt += f" 主 Prompt 核心画面参考：{prompt_hint}"

    return {
        "summary": f"用于生成“{hot_keyword}”相关的{dimension_name}现金贷广告素材。",
        "scene": f"{dimension_name}；{context}",
        "target_audience": target_group,
        "pain_point": pain_point,
        "copy_direction": f"{conversion}；语气：{tone}",
        "editable_prompt": editable_prompt,
    }


def _normalize_prompt_chinese_info(parsed: dict[str, Any], fallback: dict[str, str]) -> dict[str, str]:
    normalized: dict[str, str] = {}
    for field, fallback_value in fallback.items():
        value = _first_text(parsed.get(field), default=fallback_value)
        if "生成失败" in value or "解读失败" in value:
            value = fallback_value
        normalized[field] = value
    return normalized


def _get_country_image_prompt_rules(country_name: str) -> dict[str, Any]:
    try:
        return COUNTRY_IMAGE_PROMPT_RULES[country_name]
    except KeyError as exc:
        supported = ", ".join(sorted(COUNTRY_IMAGE_PROMPT_RULES))
        raise ValueError(f"Unsupported image prompt country: {country_name}. Supported countries: {supported}") from exc


def get_country_image_prompt_rules_by_market(market: str) -> dict[str, Any]:
    market_key = _first_text(market, default="ph").lower()
    country_name_by_market = {
        "ph": "Philippines",
        "mx": "Mexico",
        "pk": "Pakistan",
        "th": "Thailand",
        "id": "Indonesia",
    }
    try:
        country_name = country_name_by_market[market_key]
    except KeyError as exc:
        supported = ", ".join(sorted(country_name_by_market))
        raise ValueError(f"Unsupported prompt generation market: {market_key}. Supported: {supported}") from exc
    return _get_country_image_prompt_rules(country_name)


def _select_business_elements(country_name: str) -> tuple[dict[str, str], ...]:
    rules = _get_country_image_prompt_rules(country_name)
    business_elements = tuple(rules["business_elements"])
    selected_count = random.randint(2, 4)
    return tuple(random.sample(business_elements, selected_count))


def _build_image_prompt_system_prompt(country_name: str) -> str:
    rules = _get_country_image_prompt_rules(country_name)
    return (
        "你是一名擅长现金贷合规广告创意的资深提示词策划。"
        f"请为{rules['market_description']}市场的现金贷广告生成一条可直接给生图模型使用的中文图片 Prompt。"
        "你要根据广告要素决定画面场景、人物或主体、痛点、情绪、构图、视觉重点、创意钩子和主文案。"
        "最终输出必须是中文单段纯文本，不要 Markdown，不要解释，不要分点。"
        f"目标长度 {IMAGE_PROMPT_MIN_CHARS}-{IMAGE_PROMPT_TARGET_MAX_CHARS} 字符，绝不超过 {IMAGE_PROMPT_MAX_CHARS} 字符。"
    )


def _build_image_prompt_user_prompt(
    elements: dict[str, Any],
    country_name: str,
    selected_business_elements: tuple[dict[str, str], ...],
    image_dimension: dict[str, str] | None = None,
) -> str:
    rules = _get_country_image_prompt_rules(country_name)
    elements_json = json.dumps(elements, ensure_ascii=False, indent=2)
    business_text = "\n".join(
        f"- {element['name']}: {element['value']} -> exact overlay text: \"{element['overlay_text']}\""
        for element in selected_business_elements
    )
    dimension_text = ""
    if image_dimension is not None:
        dimension_text = f"""

Required image dimension:
- Dimension name: {image_dimension['name']}
- Dimension instruction: {image_dimension['instruction']}
- Every visual choice must be explicitly connected to the ad material elements JSON, including the scene,
  subject or absence of people, props, pain point, visual metaphor, and conversion-focused main copy.
""".rstrip()

    return f"""
广告要素 JSON：
{elements_json}

请基于以上信息生成一条社交媒体广告图片中文 Prompt。
{dimension_text}

业务文案素材：
- 根据广告要素和下列业务要素设计创意主文案。
- 以下业务展示文案需要原样放入 Prompt：
{business_text}
- 额外生成一段热点相关短文案，必须和 hot_keyword/context 相关，使用目标市场自然语言，放入英文双引号，长度控制在 6-12 个词或 8-24 个字内。
- 请在 Prompt 中说明这些文案的画面位置设想：热点短文案尽量安排在画面垂直中部，业务文案可放在侧边、中下部或主体旁的信息区。
- 这里不要加入法务风险提示，它会在图片生成后由后处理贴到右上角。

输出格式：
- 目标长度 {IMAGE_PROMPT_MIN_CHARS}-{IMAGE_PROMPT_TARGET_MAX_CHARS} 字符；硬上限 {IMAGE_PROMPT_MAX_CHARS} 字符。
- 只用一个紧凑自然段，不要列表，不要重复约束，不要空话。
- 只保留最有助于转化和出图的关键场景信息。

创意画面 brief：
- 画面需要有创意钩子、突出风格和强第一眼吸引力，适合社交媒体信息流中快速抓住注意力。
- 视觉风格要明确可感知，例如电影感商业摄影、强对比色彩、戏剧化光影、夸张但真实的生活场景、清晰视觉隐喻或动态瞬间；不要生成普通摆拍或平淡产品图。
- 创意表达来自广告要素里的痛点、场景和人群，避免为了炫技加入无关元素。
- 要兼顾点击欲和合规性，突出用户痛点与现金贷的帮助场景。
- 描述清楚主体、道具、背景、情绪、光线、色彩和视觉焦点，让生图模型能直接理解画面。
""".strip()


def _clean_model_prompt(value: str) -> str:
    text = (value or "").strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return " ".join(text.split())


def _log_invalid_model_response(
    *,
    reason: str,
    elements: dict[str, Any],
    country_name: str,
    raw_response: str,
    rewritten_raw_response: str | None = None,
) -> None:
    payload: dict[str, Any] = {
        "reason": reason,
        "country_name": country_name,
        "ad_material_elements": elements,
        "raw_response": raw_response,
    }
    if rewritten_raw_response is not None:
        payload["rewritten_raw_response"] = rewritten_raw_response

    logger.error(
        "Invalid image prompt response from model. reason=%s country=%s payload=%s",
        reason,
        country_name,
        json.dumps(payload, ensure_ascii=False),
    )


def _raise_invalid_model_prompt(
    *,
    reason: str,
    elements: dict[str, Any],
    country_name: str,
    raw_response: str,
    rewritten_raw_response: str | None = None,
) -> NoReturn:
    _log_invalid_model_response(
        reason=reason,
        elements=elements,
        country_name=country_name,
        raw_response=raw_response,
        rewritten_raw_response=rewritten_raw_response,
    )
    raise ValueError(f"Invalid image prompt response from model: {reason}.")


def _image_prompt_validation_reason(
    prompt: str,
) -> str | None:
    cleaned = _clean_model_prompt(prompt)
    if not cleaned:
        return "empty_response"
    if len(cleaned) > IMAGE_PROMPT_MAX_CHARS:
        return "prompt_too_long"
    return None


def _rewrite_complete_prompt_response(
    client: LlmClient,
    elements: dict[str, Any],
    country_name: str,
    previous_prompt: str,
    selected_business_elements: tuple[dict[str, str], ...],
    image_dimension: dict[str, str] | None = None,
    validation_reason: str | None = None,
) -> tuple[str, str]:
    rules = _get_country_image_prompt_rules(country_name)
    business_text = "\n".join(
        f"- {element['name']}: {element['value']} -> exact overlay text: \"{element['overlay_text']}\""
        for element in selected_business_elements
    )
    dimension_text = ""
    if image_dimension is not None:
        dimension_text = (
            f"\n\nRequired image dimension:\n"
            f"- Dimension name: {image_dimension['name']}\n"
            f"- Dimension instruction: {image_dimension['instruction']}\n"
            "- Keep the scene, subject or absence of people, props, pain point, visual metaphor, and main copy "
            "connected to the ad material elements JSON."
        )

    rewrite_text = _chat_with_retries(
        client,
        (
            "请把上一版结果改写成一条完整、可直接给生图模型使用的中文图片 Prompt。"
            f"目标是 {country_name} 市场 1:1 现金贷社交媒体广告图。"
            "保留上一版里有价值的场景想法，但要修复缺失、偏弱或不合规的地方。"
            "只返回修订后的最终 Prompt。\n\n"
            f"当前要修复的问题：{validation_reason or 'unknown'}。\n\n"
            "请按以下改写要求输出：\n"
            f"- 长度目标 {IMAGE_PROMPT_MIN_CHARS}-{IMAGE_PROMPT_TARGET_MAX_CHARS} 字符，硬上限 {IMAGE_PROMPT_MAX_CHARS} 字符。\n"
            "- 只输出中文纯文本，不要 Markdown，不要解释。\n"
            "- 所有要求保留的引号文案需要逐字保留。\n"
            "- 需要保留一段和 hot_keyword/context 相关的热点短文案，使用英文双引号标出。\n"
            "- 需要说明业务文案和热点短文案的画面位置设想：热点短文案尽量安排在画面垂直中部，业务文案可放在侧边、中下部或主体旁的信息区。\n"
            "- 不要加入法务风险提示，它会在图片生成后由后处理贴到右上角。\n"
            "- 画面需要有创意钩子、突出风格和强第一眼吸引力，避免普通摆拍或平淡产品图。\n"
            "- 视觉风格需要明确可感知，创意表达来自广告要素里的痛点、场景和人群，避免无关炫技元素。\n"
            "- 场景、目标人群、痛点、道具、视觉气质、构图和创意主文案都要基于广告要素 JSON。\n"
            "- 只保留必要信息，删掉空话、重复描述、过长修饰语和次要细节。\n\n"
            f"广告要素 JSON：\n{json.dumps(elements, ensure_ascii=False, indent=2)}\n\n"
            f"必须保留的业务展示文案：\n{business_text}\n\n"
            f"{dimension_text}\n\n"
            f"上一版 Prompt：\n{previous_prompt}"
        ),
        purpose="rewriting image prompt",
        temperature=0.6,
        top_p=0.8,
        top_k=40,
        max_output_tokens=IMAGE_PROMPT_MAX_OUTPUT_TOKENS,
    )
    prompt = _clean_model_prompt(rewrite_text)
    if not prompt:
        raise ValueError("Empty rewritten image prompt response from model")
    return prompt, rewrite_text


def _rewrite_complete_prompt(
    client: LlmClient,
    elements: dict[str, Any],
    country_name: str,
    previous_prompt: str,
    image_dimension: dict[str, str] | None = None,
) -> str:
    selected_business_elements = _select_business_elements(country_name)
    prompt, _ = _rewrite_complete_prompt_response(
        client,
        elements,
        country_name,
        previous_prompt,
        selected_business_elements,
        image_dimension,
        None,
    )
    return prompt


def _generate_model_image_prompt(
    client: LlmClient,
    elements: dict[str, Any],
    country_name: str,
    image_dimension: dict[str, str] | None = None,
) -> str:
    rules = _get_country_image_prompt_rules(country_name)
    selected_business_elements = _select_business_elements(country_name)

    system_prompt = _build_image_prompt_system_prompt(country_name)
    user_prompt = _build_image_prompt_user_prompt(
        elements,
        country_name,
        selected_business_elements,
        image_dimension,
    )
    response_text = _chat_with_retries(
        client,
        user_prompt,
        purpose="generating image prompt",
        temperature=0.6,
        top_p=0.9,
        top_k=40,
        max_output_tokens=IMAGE_PROMPT_MAX_OUTPUT_TOKENS,
        system_prompt=system_prompt,
    )
    prompt = _clean_model_prompt(response_text)
    validation_reason = _image_prompt_validation_reason(prompt)
    if validation_reason == "empty_response":
        _raise_invalid_model_prompt(
            reason="empty_response",
            elements=elements,
            country_name=country_name,
            raw_response=response_text,
        )
    rewritten_raw_response: str | None = None
    for attempt in range(1, IMAGE_PROMPT_REWRITE_MAX_ATTEMPTS + 1):
        if not validation_reason:
            break
        logger.warning(
            "Image prompt validation failed; rewriting. reason=%s attempt=%s/%s current_chars=%s",
            validation_reason,
            attempt,
            IMAGE_PROMPT_REWRITE_MAX_ATTEMPTS,
            len(_clean_model_prompt(prompt)),
        )
        try:
            prompt, rewritten_raw_response = _rewrite_complete_prompt_response(
                client,
                elements,
                country_name,
                prompt,
                selected_business_elements,
                image_dimension,
                validation_reason,
            )
        except ValueError:
            _raise_invalid_model_prompt(
                reason=f"rewrite_failed_for_{validation_reason}",
                elements=elements,
                country_name=country_name,
                raw_response=response_text,
                rewritten_raw_response=rewritten_raw_response,
            )
        validation_reason = _image_prompt_validation_reason(prompt)
    if validation_reason:
        _raise_invalid_model_prompt(
            reason=f"rewritten_prompt_invalid_{validation_reason}",
            elements=elements,
            country_name=country_name,
            raw_response=response_text,
            rewritten_raw_response=rewritten_raw_response,
        )

    return prompt


def _generate_prompt_chinese_info(
    client: LlmClient,
    *,
    prompt: str,
    elements: dict[str, Any],
    image_dimension: dict[str, str] | None = None,
) -> dict[str, str]:
    return _build_prompt_chinese_info_fallback(
        prompt=prompt,
        elements=elements,
        image_dimension=image_dimension,
    )


def build_general_image_prompt(
    record: dict[str, Any],
    market: str,
    client: LlmClient | None = None,
    image_dimension: dict[str, str] | None = None,
) -> dict[str, Any]:
    normalized_market = get_market_strategy(market)
    market_key = normalized_market.aliases[0]
    elements = record.get("ad_material_elements") or {}
    if not isinstance(elements, dict):
        elements = {}

    country_name_by_market = {
        "ph": "Philippines",
        "mx": "Mexico",
        "pk": "Pakistan",
        "th": "Thailand",
        "id": "Indonesia",
    }
    try:
        country_name = country_name_by_market[market_key]
    except KeyError as exc:
        supported = ", ".join(sorted(country_name_by_market))
        raise ValueError(f"Unsupported prompt generation market: {market_key}. Supported: {supported}") from exc
    prompt = _generate_model_image_prompt(client, elements, country_name, image_dimension)
    item = {
        "post_id": record.get("post_id"),
        "source_url": record.get("source_url") or record.get("url"),
        "general_image_prompt": prompt,
        "source_title": record.get("title") or record.get("source_content"),
        "source_ad_material_elements": elements,
        "source_hotspot_cn": record.get("hotspot_cn") or {},
        "source_post_content": _text(record.get("source_content")),
    }
    prompt_cn = _generate_prompt_chinese_info(
        client,
        prompt=prompt,
        elements=elements,
        image_dimension=image_dimension,
    )
    item["prompt_cn"] = prompt_cn
    item["general_image_prompt_cn"] = prompt_cn.get("editable_prompt", "")
    if image_dimension is not None:
        item["image_prompt_dimension_id"] = image_dimension["id"]
        item["image_prompt_dimension_name"] = image_dimension["name"]
    return item


def generate_image_prompt_items(
    records: list[dict[str, Any]],
    market: str,
    client: LlmClient | None = None,
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    total_records = len(records)
    total_dimensions = len(IMAGE_PROMPT_DIMENSIONS)
    prompt_client = client or GeminiClient()

    for record_index, record in enumerate(records, start=1):
        post_id = _text(record.get("post_id"))
        dimension_results: list[dict[str, Any] | None] = [None] * total_dimensions
        max_workers = min(IMAGE_PROMPT_DIMENSION_MAX_WORKERS, total_dimensions)

        def generate_dimension(dimension_index: int, image_dimension: dict[str, str]) -> tuple[int, dict[str, Any]]:
            logger.info(
                "Generating image prompt. record=%s/%s post_id=%s dimension=%s/%s dimension_name=%s",
                record_index,
                total_records,
                post_id,
                dimension_index,
                total_dimensions,
                image_dimension["name"],
            )
            item = build_general_image_prompt(record, market, prompt_client, image_dimension)
            logger.info(
                "Generated image prompt. record=%s/%s post_id=%s dimension=%s/%s dimension_name=%s",
                record_index,
                total_records,
                post_id,
                dimension_index,
                total_dimensions,
                image_dimension["name"],
            )
            return dimension_index, item

        with ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="image-prompt") as executor:
            futures = [
                executor.submit(generate_dimension, dimension_index, image_dimension)
                for dimension_index, image_dimension in enumerate(IMAGE_PROMPT_DIMENSIONS, start=1)
            ]
            for future in as_completed(futures):
                dimension_index, item = future.result()
                dimension_results[dimension_index - 1] = item

        items.extend(item for item in dimension_results if item is not None)
    return items
