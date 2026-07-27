import json
import logging
import mimetypes
import tempfile
import time
from base64 import b64decode, b64encode
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path
from typing import Any

import requests
from google.auth.transport.requests import Request
from google.oauth2 import service_account

from core.creative_generation.image.jimeng import (
    _build_output_path,
    _resize_image_to_exact,
    parse_size_specs,
)
from core.creative_generation.image.prompt_constraints import (
    SizeSpec,
    build_gemini_scene_prompt,
    build_gemini_ad_production_prompt,
    build_size_prompt,
)
from core.creative_generation.image.postprocess import (
    overlay_logo_top_left,
    overlay_risk_notice_top_right,
)
from core.domain import CreativePrompt, GeneratedAsset

logger = logging.getLogger(__name__)


SUPPORTED_GEMINI_ASPECT_RATIOS = {
    "1:1": 1 / 1,
    "1:4": 1 / 4,
    "1:8": 1 / 8,
    "2:3": 2 / 3,
    "3:2": 3 / 2,
    "3:4": 3 / 4,
    "4:1": 4 / 1,
    "4:3": 4 / 3,
    "4:5": 4 / 5,
    "5:4": 5 / 4,
    "8:1": 8 / 1,
    "9:16": 9 / 16,
    "16:9": 16 / 9,
    "21:9": 21 / 9,
}


@dataclass
class VertexGeminiImageConfig:
    service_account_path: str
    model_name: str
    region: str
    request_timeout_seconds: int
    output_file_extension: str
    size_specs: list[SizeSpec] = field(default_factory=list)
    default_image_urls: list[str] = field(default_factory=list)
    app_preview_image_urls: list[str] = field(default_factory=list)
    logo_path: str = "logo.png"
    app_preview_image_paths: list[str] = field(default_factory=list)


def _load_service_account(
    config: VertexGeminiImageConfig,
) -> tuple[service_account.Credentials, str]:
    service_account_path = Path(config.service_account_path).expanduser()
    if not service_account_path.exists():
        raise FileNotFoundError(f"Service Account file not found: {service_account_path}")

    credentials = service_account.Credentials.from_service_account_file(
        str(service_account_path),
        scopes=["https://www.googleapis.com/auth/cloud-platform"],
    )
    with service_account_path.open("r", encoding="utf-8") as file:
        service_account_payload = json.load(file)

    project_id = service_account_payload.get("project_id")
    if not project_id:
        raise ValueError("Missing project_id in Service Account JSON")

    credentials.refresh(Request())
    return credentials, str(project_id)


def _vertex_generate_content_url(project_id: str, region: str, model_name: str) -> str:
    location = region.strip() or "global"
    host = (
        "aiplatform.googleapis.com"
        if location == "global"
        else f"{location}-aiplatform.googleapis.com"
    )
    return (
        f"https://{host}/v1/projects/{project_id}/locations/{location}"
        f"/publishers/google/models/{model_name}:generateContent"
    )


def _closest_gemini_aspect_ratio(size_spec: SizeSpec) -> str:
    target_ratio = size_spec.width / size_spec.height
    return min(
        SUPPORTED_GEMINI_ASPECT_RATIOS,
        key=lambda label: abs(SUPPORTED_GEMINI_ASPECT_RATIOS[label] - target_ratio),
    )


def _gemini_image_size_for_target(size_spec: SizeSpec) -> str:
    ratio = size_spec.width / size_spec.height
    if ratio > 1.5:
        return "2K"
    long_edge = max(size_spec.width, size_spec.height)
    if long_edge >= 3072:
        return "4K"
    if long_edge >= 1536:
        return "2K"
    return "1K"


def _build_generation_config(size_spec: SizeSpec | None = None) -> dict[str, Any]:
    generation_config: dict[str, Any] = {
        "responseModalities": ["IMAGE"],
        "candidateCount": 1,
        "imageConfig": {
            "imageSize": "1K",
            "personGeneration": "ALLOW_ADULT",
            "prominentPeople": "BLOCK_PROMINENT_PEOPLE",
            "imageOutputOptions": {
                "mimeType": "image/png",
            },
        },
    }
    if size_spec is not None:
        generation_config["imageConfig"]["aspectRatio"] = _closest_gemini_aspect_ratio(
            size_spec
        )
        generation_config["imageConfig"]["imageSize"] = _gemini_image_size_for_target(size_spec)
    return generation_config


def _guess_mime_type(source: str, content_type: str = "") -> str:
    if content_type:
        return content_type.split(";", maxsplit=1)[0].strip() or "image/png"
    guessed, _ = mimetypes.guess_type(source)
    return guessed or "image/png"


def _load_image_part_from_url(url: str, timeout: int) -> dict[str, Any]:
    response = requests.get(url, timeout=timeout)
    response.raise_for_status()
    return {
        "inlineData": {
            "mimeType": _guess_mime_type(url, response.headers.get("Content-Type", "")),
            "data": b64encode(response.content).decode("utf-8"),
        }
    }


def _load_image_part_from_path(path: str) -> dict[str, Any]:
    image_path = Path(path).expanduser()
    if not image_path.exists():
        raise FileNotFoundError(f"Gemini reference image file not found: {image_path}")
    return {
        "inlineData": {
            "mimeType": _guess_mime_type(str(image_path)),
            "data": b64encode(image_path.read_bytes()).decode("utf-8"),
        }
    }


def _extract_first_inline_image(response_data: dict[str, Any]) -> tuple[bytes, str]:
    text_parts: list[str] = []
    for candidate in response_data.get("candidates", []):
        content = candidate.get("content") if isinstance(candidate, dict) else None
        parts = content.get("parts", []) if isinstance(content, dict) else []
        for part in parts:
            if not isinstance(part, dict):
                continue
            inline_data = part.get("inlineData") or part.get("inline_data")
            if isinstance(inline_data, dict) and inline_data.get("data"):
                mime_type = str(
                    inline_data.get("mimeType")
                    or inline_data.get("mime_type")
                    or "image/png"
                )
                return b64decode(str(inline_data["data"])), mime_type
            text = part.get("text")
            if text:
                text_parts.append(str(text))
    text_detail = " ".join(text_parts).strip()
    if text_detail:
        raise ValueError(f"Vertex Gemini returned no image content. text={text_detail}")
    raise ValueError("Vertex Gemini returned no image content")


def _resize_image_bytes_to_exact(image_bytes: bytes, target_width: int, target_height: int) -> bytes:
    from PIL import Image

    with Image.open(BytesIO(image_bytes)) as image:
        image = image.convert("RGBA")
        target_ratio = target_width / target_height
        image_ratio = image.width / image.height

        # For landscape outputs, preserve full vertical space when the source is wide enough,
        # so we only trim the left/right edges and avoid eating top/bottom copy.
        if target_ratio > 1 and image_ratio >= target_ratio:
            height_scale = target_height / image.height
            resized_width = max(1, int(round(image.width * height_scale)))
            resized = image.resize((resized_width, target_height), Image.LANCZOS)
            crop_left = max(0, (resized_width - target_width) // 2)
            crop_top = 0
        else:
            cover_scale = max(target_width / image.width, target_height / image.height)
            cover_width = max(1, int(round(image.width * cover_scale)))
            cover_height = max(1, int(round(image.height * cover_scale)))
            resized = image.resize((cover_width, cover_height), Image.LANCZOS)
            crop_left = max(0, (cover_width - target_width) // 2)
            crop_top = max(0, (cover_height - target_height) // 2)
        canvas = resized.crop((
            crop_left,
            crop_top,
            crop_left + target_width,
            crop_top + target_height,
        ))
    output = BytesIO()
    canvas.save(output, format="PNG")
    return output.getvalue()


class VertexGeminiImageGenerator:
    def __init__(self, config: VertexGeminiImageConfig) -> None:
        self.config = config
        self.provider = config.model_name
        self.credentials, self.project_id = _load_service_account(config)

    def _generate_image_bytes(
        self,
        prompt: str,
        size_spec: SizeSpec | None = None,
        image_urls: list[str] | None = None,
        image_paths: list[str] | None = None,
    ) -> tuple[bytes, str, dict[str, Any]]:
        self.credentials.refresh(Request())
        parts: list[dict[str, Any]] = [
            {
                "text": (
                    f"{prompt} Generate exactly one polished advertising image. "
                    "Return image output."
                )
            }
        ]
        for image_url in image_urls or []:
            parts.append(
                _load_image_part_from_url(
                    image_url,
                    self.config.request_timeout_seconds,
                )
            )
        for image_path in image_paths or []:
            parts.append(_load_image_part_from_path(image_path))

        response = requests.post(
            _vertex_generate_content_url(
                project_id=self.project_id,
                region=self.config.region,
                model_name=self.config.model_name,
            ),
            headers={
                "Authorization": f"Bearer {self.credentials.token}",
                "Content-Type": "application/json",
            },
            json={
                "contents": [
                    {
                        "role": "user",
                        "parts": parts,
                    }
                ],
                "generationConfig": _build_generation_config(size_spec),
            },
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
        image_bytes, mime_type = _extract_first_inline_image(response_data)
        return image_bytes, mime_type, response_data

    def generate(self, prompt: CreativePrompt) -> GeneratedAsset:
        output_dir = Path(prompt.metadata.get("output_dir", "data/processed/material"))
        persist_mode = str(prompt.metadata.get("persist_mode", "disk")).strip().lower()
        if persist_mode != "memory":
            output_dir.mkdir(parents=True, exist_ok=True)
        file_stem = str(prompt.metadata.get("file_stem", "image"))
        extension = self.config.output_file_extension.strip(".") or "png"

        size_specs = parse_size_specs(prompt.metadata.get("size_specs")) or parse_size_specs(
            prompt.metadata.get("size_spec")
        ) or list(self.config.size_specs)
        specs_to_generate = size_specs or [None]
        image_urls: list[str] = []
        runtime_image_urls = prompt.metadata.get("image_urls")
        if isinstance(runtime_image_urls, list):
            image_urls.extend(str(item).strip() for item in runtime_image_urls if str(item).strip())
        reference_image_urls = list(dict.fromkeys(image_urls))
        runtime_image_paths = prompt.metadata.get("image_paths")
        reference_image_paths: list[str] = []
        if isinstance(runtime_image_paths, list):
            reference_image_paths.extend(
                str(item).strip() for item in runtime_image_paths if str(item).strip()
            )
        reference_image_paths = list(dict.fromkeys(reference_image_paths))

        generated_assets: list[dict[str, Any]] = []
        anchor_image_path = ""
        use_temp_anchor = len(specs_to_generate) > 1
        temp_anchor_dir: tempfile.TemporaryDirectory[str] | None = None
        try:
            if use_temp_anchor:
                temp_anchor_dir = tempfile.TemporaryDirectory(prefix="td-hotdata-gemini-anchor-")

            for size_spec in specs_to_generate:
                overlay_texts = prompt.metadata.get("overlay_texts")
                if not isinstance(overlay_texts, list):
                    overlay_texts = []
                risk_notice = str(prompt.metadata.get("risk_notice") or "").strip()
                hotspot_overlay_text = str(
                    prompt.metadata.get("hotspot_overlay_text") or ""
                ).strip()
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
                    has_anchor_reference=bool(anchor_image_path),
                )

                request_image_paths = list(reference_image_paths)
                if anchor_image_path:
                    request_image_paths.append(anchor_image_path)

                size_label = size_spec.label if size_spec is not None else "default"
                started_at = time.monotonic()
                try:
                    image_bytes, mime_type, response_data = self._generate_image_bytes(
                        final_prompt,
                        size_spec,
                        reference_image_urls,
                        request_image_paths,
                    )
                    output_path = _build_output_path(output_dir, file_stem, extension, size_spec)
                    if size_spec is not None:
                        image_bytes = _resize_image_bytes_to_exact(image_bytes, size_spec.width, size_spec.height)
                    if not anchor_image_path and temp_anchor_dir is not None:
                        temp_anchor_path = Path(temp_anchor_dir.name) / output_path.name
                        temp_anchor_path.write_bytes(image_bytes)
                        anchor_image_path = str(temp_anchor_path)
                    if self.config.logo_path:
                        image_bytes = overlay_logo_top_left(image_bytes, self.config.logo_path)
                    image_bytes = overlay_risk_notice_top_right(image_bytes, risk_notice)
                    if persist_mode != "memory":
                        output_path.write_bytes(image_bytes)
                    elapsed_seconds = time.monotonic() - started_at
                    logger.info(
                        "Generated Vertex Gemini image. model=%s filename=%s size_label=%s mime_type=%s elapsed_seconds=%.2f",
                        self.config.model_name,
                        output_path.name,
                        size_label,
                        mime_type,
                        elapsed_seconds,
                    )
                except Exception:
                    elapsed_seconds = time.monotonic() - started_at
                    logger.exception(
                        (
                            "Vertex Gemini image generation failed. model=%s size_label=%s "
                            "width=%s height=%s gemini_aspect_ratio=%s gemini_image_size=%s "
                            "elapsed_seconds=%.2f prompt_chars=%s reference_image_urls=%s "
                            "reference_image_paths=%s has_anchor_reference=%s"
                        ),
                        self.config.model_name,
                        size_label,
                        size_spec.width if size_spec is not None else None,
                        size_spec.height if size_spec is not None else None,
                        _closest_gemini_aspect_ratio(size_spec) if size_spec is not None else None,
                        _gemini_image_size_for_target(size_spec) if size_spec is not None else None,
                        elapsed_seconds,
                        len(final_prompt),
                        len(reference_image_urls),
                        len(request_image_paths),
                        bool(anchor_image_path),
                    )
                    raise

                asset_uri = output_path.name if persist_mode == "memory" else str(output_path)
                metadata: dict[str, Any] = {
                    "model": self.config.model_name,
                    "region": self.config.region,
                    "uri": asset_uri,
                    "file_name": output_path.name,
                    "mime_type": mime_type,
                    "prompt": final_prompt,
                    "reference_image_urls": reference_image_urls,
                    "reference_image_paths": request_image_paths,
                    "content_blob": image_bytes,
                }
                if size_spec is not None:
                    metadata["size"] = {
                        "label": size_spec.label,
                        "width": size_spec.width,
                        "height": size_spec.height,
                        "gemini_aspect_ratio": _closest_gemini_aspect_ratio(size_spec),
                        "gemini_image_size": _gemini_image_size_for_target(size_spec),
                    }
                usage_metadata = response_data.get("usageMetadata")
                if usage_metadata is not None:
                    metadata["usage_metadata"] = usage_metadata
                generated_assets.append(metadata)
        finally:
            if temp_anchor_dir is not None:
                temp_anchor_dir.cleanup()

        first_asset = generated_assets[0]
        return GeneratedAsset(
            asset_type=prompt.asset_type,
            provider=self.provider,
            uri=str(first_asset["uri"]),
            metadata={
                "model": self.config.model_name,
                "region": self.config.region,
                "assets": generated_assets,
            },
        )
