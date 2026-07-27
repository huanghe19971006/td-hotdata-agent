import json
import logging
import time
from base64 import b64encode
from pathlib import Path
from typing import Any

from config.settings import BASE_DIR, ProviderConfig
from core.creative_generation.image.jimeng import (
    JimengConfig,
    JimengImageGenerator,
    parse_size_specs,
)
from core.creative_generation.image.openai_image import (
    OpenAIImageConfig,
    OpenAIImageGenerator,
)
from core.creative_generation.image.prompt_constraints import extract_quoted_texts
from core.creative_generation.image.vertex_gemini import (
    VertexGeminiImageConfig,
    VertexGeminiImageGenerator,
)
from core.domain import CreativePrompt, GeneratedAsset
from core.prompt_generation.image_prompts import get_country_image_prompt_rules_by_market

logger = logging.getLogger(__name__)


def _serialize_generated_asset_for_client(asset: GeneratedAsset) -> dict[str, Any]:
    payload = dict(asset.metadata)
    content_blob = payload.pop("content_blob", None)
    if content_blob is not None:
        payload["content_base64"] = b64encode(content_blob).decode("ascii")
    payload["url"] = str(payload.get("uri") or asset.uri or "")
    payload["provider"] = asset.provider
    return payload


def _parse_json_dict(raw: str, env_name: str) -> dict:
    if not raw.strip():
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{env_name} is not valid JSON: {exc}") from exc
    if not isinstance(parsed, dict):
        raise ValueError(f"{env_name} must be a JSON object")
    return parsed


def _parse_env_string_list(raw: str) -> list[str]:
    value = raw.strip()
    if not value:
        return []
    if value.startswith("["):
        parsed = json.loads(value)
        if not isinstance(parsed, list):
            raise ValueError("Expected JSON array string")
        return [str(item).strip() for item in parsed if str(item).strip()]
    return [item.strip() for item in value.split(",") if item.strip()]


def _existing_optional_path(path: str) -> str:
    value = path.strip()
    if not value:
        return ""
    candidate = Path(value).expanduser()
    if not candidate.is_absolute():
        base_dir_candidate = BASE_DIR / candidate
        if base_dir_candidate.exists():
            return str(base_dir_candidate)
        candidate = Path.cwd() / candidate
    if candidate.exists():
        return str(candidate)
    logger.warning("Skipping missing reference asset path: %s", value)
    return ""


def _existing_optional_paths(paths: list[str]) -> list[str]:
    existing: list[str] = []
    for path in paths:
        resolved = _existing_optional_path(path)
        if resolved:
            existing.append(resolved)
    return existing


def _expand_generated_asset_variants(asset: GeneratedAsset) -> list[GeneratedAsset]:
    variants = asset.metadata.get("assets")
    if not isinstance(variants, list) or not variants:
        return [asset]

    expanded: list[GeneratedAsset] = []
    for variant in variants:
        if not isinstance(variant, dict):
            continue
        uri = str(variant.get("uri") or "").strip()
        if not uri:
            continue
        expanded.append(
            GeneratedAsset(
                asset_type=asset.asset_type,
                provider=asset.provider,
                uri=uri,
                metadata=variant,
            )
        )
    return expanded or [asset]


def _resolve_overlay_texts_and_risk_notice(
    record: dict[str, Any],
    prompt_text: str,
) -> tuple[list[str], str | None]:
    overlay_texts = extract_quoted_texts(prompt_text)
    elements = record.get("source_ad_material_elements") or {}
    if not isinstance(elements, dict):
        elements = {}
    market = str(elements.get("market") or "ph")
    try:
        rules = get_country_image_prompt_rules_by_market(market)
    except ValueError:
        normalized = [text.strip() for text in overlay_texts if text.strip()]
        return normalized[:4], None
    allowed_overlay_texts = [
        str(item.get("overlay_text") or "").strip()
        for item in rules["business_elements"]
        if str(item.get("overlay_text") or "").strip()
    ]
    allowed_overlay_text_set = set(allowed_overlay_texts)
    overlay_texts = [text.strip() for text in overlay_texts if text.strip() in allowed_overlay_text_set]
    if not overlay_texts:
        overlay_texts = allowed_overlay_texts[:4]
    if len(overlay_texts) < 2:
        for text in allowed_overlay_texts:
            if text not in overlay_texts:
                overlay_texts.append(text)
            if len(overlay_texts) >= 2:
                break
    overlay_texts = overlay_texts[:4]
    return overlay_texts, str(rules.get("risk_notice") or "").strip() or None


def _shorten_overlay_copy(text: str, max_chars: int = 48) -> str:
    normalized = " ".join(str(text or "").split())
    if len(normalized) <= max_chars:
        return normalized
    return normalized[:max_chars].rstrip(" ,，.。:：;；") + "..."


def _resolve_hotspot_overlay_text(
    record: dict[str, Any],
    prompt_text: str,
    business_overlay_texts: list[str],
) -> str | None:
    elements = record.get("source_ad_material_elements") or {}
    if not isinstance(elements, dict):
        elements = {}
    hotspot_cn = record.get("source_hotspot_cn") or record.get("hotspot_cn") or {}
    if not isinstance(hotspot_cn, dict):
        hotspot_cn = {}
    business_overlay_set = {text.strip() for text in business_overlay_texts if text.strip()}

    hot_keyword = str(elements.get("hot_keyword") or "").strip()
    for quoted_text in extract_quoted_texts(prompt_text):
        text = quoted_text.strip()
        if not text or text in business_overlay_set:
            continue
        if hot_keyword and hot_keyword.lower() in text.lower():
            return _shorten_overlay_copy(text)

    fallback = (
        hot_keyword
        or hotspot_cn.get("title")
        or record.get("source_title")
        or record.get("title")
    )
    fallback_text = _shorten_overlay_copy(str(fallback or "").strip())
    return fallback_text or None


def generate_asset(prompt: CreativePrompt, provider: str) -> GeneratedAsset:
    if provider.startswith("gpt-image-") or provider in {"openai", "openai_images"}:
        model_name = provider if provider.startswith("gpt-image-") else ProviderConfig.OPENAI_IMAGE_MODEL
        logo_path = _existing_optional_path(ProviderConfig.OPENAI_IMAGE_LOGO_PATH)
        if not logo_path:
            logger.warning(
                "OpenAI logo overlay is required but logo asset is unavailable. configured_path=%s base_dir=%s cwd=%s",
                ProviderConfig.OPENAI_IMAGE_LOGO_PATH,
                BASE_DIR,
                Path.cwd(),
            )
        config = OpenAIImageConfig(
            api_key=ProviderConfig.OPENAI_IMAGE_API_KEY,
            model_name=model_name,
            base_url=ProviderConfig.OPENAI_IMAGE_BASE_URL,
            request_timeout_seconds=ProviderConfig.OPENAI_IMAGE_REQUEST_TIMEOUT_SECONDS,
            output_file_extension=ProviderConfig.OPENAI_IMAGE_FILE_EXTENSION,
            output_format=ProviderConfig.OPENAI_IMAGE_OUTPUT_FORMAT,
            quality=ProviderConfig.OPENAI_IMAGE_QUALITY,
            background=ProviderConfig.OPENAI_IMAGE_BACKGROUND,
            moderation=ProviderConfig.OPENAI_IMAGE_MODERATION,
            output_compression=ProviderConfig.OPENAI_IMAGE_OUTPUT_COMPRESSION,
            size_specs=parse_size_specs(ProviderConfig.OPENAI_IMAGE_SIZE_SPECS),
            logo_path=logo_path,
        )
        return OpenAIImageGenerator(config).generate(prompt)

    if provider == "jimeng":
        logo_path = _existing_optional_path(ProviderConfig.JIMENG_IMAGE_LOGO_PATH)
        if not logo_path:
            logger.warning(
                "Jimeng logo overlay is required but logo asset is unavailable. configured_path=%s base_dir=%s cwd=%s",
                ProviderConfig.JIMENG_IMAGE_LOGO_PATH,
                BASE_DIR,
                Path.cwd(),
            )
        config = JimengConfig(
            generate_url=ProviderConfig.JIMENG_GENERATE_URL,
            req_key=ProviderConfig.JIMENG_REQ_KEY,
            access_key_id=ProviderConfig.JIMENG_ACCESS_KEY_ID,
            secret_access_key=ProviderConfig.JIMENG_SECRET_ACCESS_KEY,
            security_token=ProviderConfig.JIMENG_SECURITY_TOKEN,
            region=ProviderConfig.JIMENG_REGION,
            service=ProviderConfig.JIMENG_SERVICE,
            version=ProviderConfig.JIMENG_VERSION,
            submit_action=ProviderConfig.JIMENG_SUBMIT_ACTION,
            result_action=ProviderConfig.JIMENG_RESULT_ACTION,
            prompt_field=ProviderConfig.JIMENG_PROMPT_FIELD,
            task_id_path=ProviderConfig.JIMENG_TASK_ID_PATH,
            status_path=ProviderConfig.JIMENG_STATUS_PATH,
            done_status=ProviderConfig.JIMENG_DONE_STATUS,
            image_urls_path=ProviderConfig.JIMENG_IMAGE_URLS_PATH,
            poll_interval_seconds=ProviderConfig.JIMENG_POLL_INTERVAL_SECONDS,
            max_poll_attempts=ProviderConfig.JIMENG_MAX_POLL_ATTEMPTS,
            request_timeout_seconds=ProviderConfig.JIMENG_REQUEST_TIMEOUT_SECONDS,
            result_retry_attempts=ProviderConfig.JIMENG_RESULT_RETRY_ATTEMPTS,
            result_retry_delay_seconds=ProviderConfig.JIMENG_RESULT_RETRY_DELAY_SECONDS,
            output_file_extension=ProviderConfig.JIMENG_FILE_EXTENSION,
            submit_extra_payload=_parse_json_dict(
                ProviderConfig.JIMENG_SUBMIT_EXTRA_PAYLOAD, "JIMENG_SUBMIT_EXTRA_PAYLOAD"
            ),
            result_extra_payload=_parse_json_dict(
                ProviderConfig.JIMENG_RESULT_EXTRA_PAYLOAD, "JIMENG_RESULT_EXTRA_PAYLOAD"
            ),
            default_image_urls=_parse_env_string_list(ProviderConfig.JIMENG_DEFAULT_IMAGE_URLS),
            app_preview_image_urls=_parse_env_string_list(ProviderConfig.JIMENG_APP_PREVIEW_IMAGE_URLS),
            app_preview_image_paths=_existing_optional_paths(
                _parse_env_string_list(ProviderConfig.JIMENG_APP_PREVIEW_IMAGE_PATHS)
            ),
            size_specs=parse_size_specs(ProviderConfig.JIMENG_SIZE_SPECS),
            logo_path=logo_path,
            super_resolution_enabled=ProviderConfig.JIMENG_SUPER_RESOLUTION_ENABLED,
            super_resolution_req_key=ProviderConfig.JIMENG_SUPER_RESOLUTION_REQ_KEY,
            super_resolution_submit_action=ProviderConfig.JIMENG_SUPER_RESOLUTION_SUBMIT_ACTION,
            super_resolution_result_action=ProviderConfig.JIMENG_SUPER_RESOLUTION_RESULT_ACTION,
            super_resolution_resolution=ProviderConfig.JIMENG_SUPER_RESOLUTION_RESOLUTION,
            super_resolution_scale=ProviderConfig.JIMENG_SUPER_RESOLUTION_SCALE,
            super_resolution_poll_interval_seconds=ProviderConfig.JIMENG_SUPER_RESOLUTION_POLL_INTERVAL_SECONDS,
            super_resolution_max_poll_attempts=ProviderConfig.JIMENG_SUPER_RESOLUTION_MAX_POLL_ATTEMPTS,
            super_resolution_result_extra_payload=_parse_json_dict(
                ProviderConfig.JIMENG_SUPER_RESOLUTION_RESULT_EXTRA_PAYLOAD,
                "JIMENG_SUPER_RESOLUTION_RESULT_EXTRA_PAYLOAD",
            ),
        )
        return JimengImageGenerator(config).generate(prompt)

    if provider.startswith("gemini-") or provider in {"vertex_gemini", "vertex_gemini_images"}:
        model_name = provider if provider.startswith("gemini-") else ProviderConfig.GEMINI_IMAGE_MODEL
        logo_path = _existing_optional_path(ProviderConfig.GEMINI_IMAGE_LOGO_PATH)
        if not logo_path:
            logger.warning(
                "Gemini logo overlay is required but logo asset is unavailable. configured_path=%s base_dir=%s cwd=%s",
                ProviderConfig.GEMINI_IMAGE_LOGO_PATH,
                BASE_DIR,
                Path.cwd(),
            )
        config = VertexGeminiImageConfig(
            service_account_path=ProviderConfig.GEMINI_IMAGE_SERVICE_ACCOUNT_PATH,
            model_name=model_name,
            region=ProviderConfig.GEMINI_IMAGE_REGION,
            request_timeout_seconds=ProviderConfig.GEMINI_IMAGE_REQUEST_TIMEOUT_SECONDS,
            output_file_extension=ProviderConfig.GEMINI_IMAGE_FILE_EXTENSION,
            size_specs=parse_size_specs(ProviderConfig.GEMINI_IMAGE_SIZE_SPECS),
            default_image_urls=_parse_env_string_list(ProviderConfig.GEMINI_IMAGE_DEFAULT_IMAGE_URLS),
            app_preview_image_urls=_parse_env_string_list(ProviderConfig.GEMINI_IMAGE_APP_PREVIEW_IMAGE_URLS),
            logo_path=logo_path,
            app_preview_image_paths=_existing_optional_paths(
                _parse_env_string_list(ProviderConfig.GEMINI_IMAGE_APP_PREVIEW_IMAGE_PATHS)
            ),
        )
        return VertexGeminiImageGenerator(config).generate(prompt)

    if provider not in ProviderConfig.SUPPORTED_IMAGE_PROVIDERS:
        raise NotImplementedError(f"Creative provider is not implemented yet: {provider}")
    raise NotImplementedError(f"Creative provider is not implemented yet: {provider}")


def _generate_images_from_prompt_records(
    records: list[dict],
    *,
    input_ref: str,
    output_dir: str,
    provider: str | None,
    prompt_indices: list[int] | None,
) -> list[GeneratedAsset]:
    provider_name = provider or ProviderConfig.DEFAULT_IMAGE_PROVIDER
    if prompt_indices:
        selected_indices = {index for index in prompt_indices if index >= 0}
        records = [record for index, record in enumerate(records) if index in selected_indices]
        if not records:
            raise ValueError("No prompts matched the selected prompt_indices.")
    assets: list[GeneratedAsset] = []
    total_records = len(records)
    logger.info(
        "Starting image generation from prompt records. input_ref=%s persist_target=%s provider=%s records=%s",
        input_ref,
        output_dir,
        provider_name,
        total_records,
    )
    for index, record in enumerate(records, start=1):
        prompt_text = str(record.get("general_image_prompt", "")).strip()
        post_id = str(record.get("post_id", "unknown"))
        dimension = str(record.get("image_prompt_dimension_id", "default"))
        if not prompt_text:
            logger.info(
                "Skipping empty image prompt. record=%s/%s post_id=%s dimension=%s",
                index,
                total_records,
                post_id,
                dimension,
            )
            continue
        stem = f"{post_id}-{dimension}"
        logger.info(
            "Processing image prompt. record=%s/%s post_id=%s dimension=%s prompt_chars=%s file_stem=%s",
            index,
            total_records,
            post_id,
            dimension,
            len(prompt_text),
            stem,
        )
        overlay_texts, risk_notice = _resolve_overlay_texts_and_risk_notice(record, prompt_text)
        hotspot_overlay_text = _resolve_hotspot_overlay_text(record, prompt_text, overlay_texts)
        logger.info(
            "Calling image generation API. provider=%s record=%s/%s post_id=%s dimension=%s file_stem=%s",
            provider_name,
            index,
            total_records,
            post_id,
            dimension,
            stem,
        )
        started_at = time.monotonic()
        asset = generate_asset(
            prompt=CreativePrompt(
                asset_type="image",
                prompt=prompt_text,
                metadata={
                    "output_dir": output_dir,
                    "persist_mode": "memory",
                    "file_stem": stem,
                    "overlay_texts": overlay_texts,
                    "hotspot_overlay_text": hotspot_overlay_text,
                    "risk_notice": risk_notice,
                },
            ),
            provider=provider_name,
        )
        elapsed_seconds = time.monotonic() - started_at
        expanded_assets = _expand_generated_asset_variants(asset)
        for expanded_asset in expanded_assets:
            expanded_asset.metadata["post_id"] = post_id
            expanded_asset.metadata["image_prompt_dimension_id"] = dimension
            expanded_asset.metadata["source_title"] = record.get("source_title")
            expanded_asset.metadata["prompt_text"] = prompt_text
        assets.extend(expanded_assets)
        logger.info(
            "Generated image asset. record=%s/%s post_id=%s dimension=%s uri=%s elapsed_seconds=%.2f generated=%s expanded=%s",
            index,
            total_records,
            post_id,
            dimension,
            asset.uri,
            elapsed_seconds,
            len(assets),
            len(expanded_assets),
        )
    logger.info(
        "Image generation from prompt records completed. input_ref=%s persist_target=%s provider=%s records=%s generated=%s",
        input_ref,
        output_dir,
        provider_name,
        total_records,
        len(assets),
    )
    return assets

def generate_images_from_prompt_records(
    prompts_ref: str,
    records: list[dict],
    provider: str | None = None,
    prompt_indices: list[int] | None = None,
) -> tuple[int, list[dict[str, Any]]]:
    generated_assets = _generate_images_from_prompt_records(
        records,
        input_ref=prompts_ref,
        output_dir="generated-assets",
        provider=provider,
        prompt_indices=prompt_indices,
    )
    browser_assets = [_serialize_generated_asset_for_client(asset) for asset in generated_assets]
    return int(time.time() * 1000), browser_assets
