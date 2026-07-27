import logging
import math
import time
from base64 import b64decode
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import requests

from core.creative_generation.image.jimeng import (
    _build_output_path,
    _resize_image_bytes_to_exact,
    parse_size_specs,
)
from core.creative_generation.image.prompt_constraints import (
    SizeSpec,
    build_gemini_ad_production_prompt,
    build_gemini_scene_prompt,
    build_size_prompt,
)
from core.creative_generation.image.postprocess import (
    overlay_logo_top_left,
    overlay_risk_notice_top_right,
)
from core.domain import CreativePrompt, GeneratedAsset

logger = logging.getLogger(__name__)


@dataclass
class OpenAIImageConfig:
    api_key: str
    model_name: str
    base_url: str
    request_timeout_seconds: int
    output_file_extension: str
    output_format: str
    quality: str
    background: str
    moderation: str
    output_compression: str
    size_specs: list[SizeSpec] = field(default_factory=list)
    logo_path: str = "logo.png"


def _round_up_to_multiple(value: int, multiple: int) -> int:
    return int(math.ceil(value / multiple) * multiple)


def _openai_size_for_target(size_spec: SizeSpec | None) -> str:
    if size_spec is None:
        return "auto"
    width = max(16, _round_up_to_multiple(size_spec.width, 16))
    height = max(16, _round_up_to_multiple(size_spec.height, 16))
    return f"{width}x{height}"


def _extract_first_image_bytes(response_data: dict[str, Any]) -> bytes:
    for item in response_data.get("data", []):
        if not isinstance(item, dict):
            continue
        b64_json = item.get("b64_json")
        if b64_json:
            return b64decode(str(b64_json))
    raise ValueError("OpenAI image generation returned no b64_json image content")


class OpenAIImageGenerator:
    def __init__(self, config: OpenAIImageConfig) -> None:
        self.config = config
        self.provider = config.model_name

    def _generate_image_bytes(
        self,
        prompt: str,
        size_spec: SizeSpec | None = None,
    ) -> tuple[bytes, dict[str, Any], str]:
        if not self.config.api_key.strip():
            raise ValueError("OPENAI_IMAGE_API_KEY is required for OpenAI image generation")

        output_format = self.config.output_format.strip().lower() or "png"
        payload: dict[str, Any] = {
            "model": self.config.model_name,
            "prompt": prompt,
            "n": 1,
            "size": _openai_size_for_target(size_spec),
            "quality": self.config.quality.strip().lower() or "auto",
            "output_format": output_format,
        }
        background = self.config.background.strip().lower()
        if background:
            payload["background"] = background
        moderation = self.config.moderation.strip().lower()
        if moderation:
            payload["moderation"] = moderation
        output_compression = self.config.output_compression.strip()
        if output_compression and output_format in {"jpeg", "webp"}:
            payload["output_compression"] = int(output_compression)
        response = requests.post(
            f"{self.config.base_url.rstrip('/')}/images/generations",
            headers={
                "Authorization": f"Bearer {self.config.api_key}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=self.config.request_timeout_seconds,
        )
        try:
            response.raise_for_status()
        except requests.HTTPError as exc:
            detail = response.text.strip()
            if detail:
                raise requests.HTTPError(
                    f"{exc}. Response body: {detail}",
                    response=response,
                ) from exc
            raise

        response_data = response.json()
        return _extract_first_image_bytes(response_data), response_data, f"image/{output_format}"

    def generate(self, prompt: CreativePrompt) -> GeneratedAsset:
        output_dir = Path(prompt.metadata.get("output_dir", "data/processed/material"))
        persist_mode = str(prompt.metadata.get("persist_mode", "disk")).strip().lower()
        if persist_mode != "memory":
            output_dir.mkdir(parents=True, exist_ok=True)
        file_stem = str(prompt.metadata.get("file_stem", "image"))
        extension = self.config.output_file_extension.strip(".") or self.config.output_format or "png"

        size_specs = parse_size_specs(prompt.metadata.get("size_specs")) or parse_size_specs(
            prompt.metadata.get("size_spec")
        ) or list(self.config.size_specs)
        specs_to_generate = size_specs or [None]

        generated_assets: list[dict[str, Any]] = []
        for size_spec in specs_to_generate:
            overlay_texts = prompt.metadata.get("overlay_texts")
            if not isinstance(overlay_texts, list):
                overlay_texts = []
            risk_notice = str(prompt.metadata.get("risk_notice") or "").strip()
            hotspot_overlay_text = str(prompt.metadata.get("hotspot_overlay_text") or "").strip()
            final_prompt = build_gemini_scene_prompt(
                prompt.prompt,
                overlay_texts,
                hotspot_overlay_text,
            )
            if size_spec is not None:
                final_prompt = build_size_prompt(
                    final_prompt,
                    size_spec,
                    include_text_integrity=False,
                    include_layout_safety=False,
                )
            final_prompt = build_gemini_ad_production_prompt(
                final_prompt,
                size_spec=size_spec,
                has_anchor_reference=False,
            )

            size_label = size_spec.label if size_spec is not None else "default"
            started_at = time.monotonic()
            try:
                image_bytes, response_data, mime_type = self._generate_image_bytes(
                    final_prompt,
                    size_spec,
                )
                output_path = _build_output_path(output_dir, file_stem, extension, size_spec)
                if size_spec is not None:
                    image_bytes = _resize_image_bytes_to_exact(
                        image_bytes,
                        size_spec.width,
                        size_spec.height,
                    )
                if self.config.logo_path:
                    image_bytes = overlay_logo_top_left(image_bytes, self.config.logo_path)
                image_bytes = overlay_risk_notice_top_right(image_bytes, risk_notice)
                if persist_mode != "memory":
                    output_path.write_bytes(image_bytes)
                elapsed_seconds = time.monotonic() - started_at
                logger.info(
                    "Generated OpenAI image. model=%s filename=%s size_label=%s requested_size=%s mime_type=%s elapsed_seconds=%.2f",
                    self.config.model_name,
                    output_path.name,
                    size_label,
                    _openai_size_for_target(size_spec),
                    mime_type,
                    elapsed_seconds,
                )
            except Exception:
                elapsed_seconds = time.monotonic() - started_at
                logger.exception(
                    "OpenAI image generation failed. model=%s size_label=%s requested_size=%s elapsed_seconds=%.2f prompt_chars=%s",
                    self.config.model_name,
                    size_label,
                    _openai_size_for_target(size_spec),
                    elapsed_seconds,
                    len(final_prompt),
                )
                raise

            asset_uri = output_path.name if persist_mode == "memory" else str(output_path)
            metadata: dict[str, Any] = {
                "model": self.config.model_name,
                "uri": asset_uri,
                "file_name": output_path.name,
                "mime_type": mime_type,
                "prompt": final_prompt,
                "content_blob": image_bytes,
            }
            if size_spec is not None:
                metadata["size"] = {
                    "label": size_spec.label,
                    "width": size_spec.width,
                    "height": size_spec.height,
                    "openai_requested_size": _openai_size_for_target(size_spec),
                }
            usage = response_data.get("usage")
            if usage is not None:
                metadata["usage"] = usage
            generated_assets.append(metadata)

        first_asset = generated_assets[0]
        return GeneratedAsset(
            asset_type=prompt.asset_type,
            provider=self.provider,
            uri=str(first_asset["uri"]),
            metadata={
                "model": self.config.model_name,
                "assets": generated_assets,
            },
        )
