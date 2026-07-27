import hashlib
import hmac
import json
import logging
import time
from base64 import b64decode, b64encode
from dataclasses import dataclass, field
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, quote, urlencode, urlparse

import requests
from core.creative_generation.image.prompt_constraints import (
    SizeSpec,
    build_complete_text_instruction,
    build_phone_physics_instruction,
    build_size_prompt,
)
from core.creative_generation.image.postprocess import (
    overlay_logo_top_left,
    overlay_risk_notice_top_right,
)
from core.domain import CreativePrompt, GeneratedAsset

logger = logging.getLogger(__name__)

JIMENG_MIN_AREA = 1024 * 1024
JIMENG_MAX_AREA = 4096 * 4096
JIMENG_MIN_RATIO = 1 / 16
JIMENG_MAX_RATIO = 16


def _hmac_sha256(key: bytes, message: str) -> bytes:
    return hmac.new(key, message.encode("utf-8"), hashlib.sha256).digest()


def _sha256_hex_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _sha256_hex_text(value: str) -> str:
    return _sha256_hex_bytes(value.encode("utf-8"))


def _normalize_header_value(value: str) -> str:
    return " ".join(value.strip().split())


def _percent_encode(value: str) -> str:
    return quote(value, safe="-_.~")


def _canonical_query_string(query_items: list[tuple[str, str]]) -> str:
    encoded_pairs = [
        (_percent_encode(str(key)), _percent_encode(str(value)))
        for key, value in query_items
    ]
    encoded_pairs.sort()
    return "&".join(f"{key}={value}" for key, value in encoded_pairs)


def _canonical_uri(path: str) -> str:
    if not path:
        return "/"
    segments = path.split("/")
    encoded_segments = [_percent_encode(segment) for segment in segments]
    result = "/".join(encoded_segments)
    return result if result.startswith("/") else f"/{result}"


def _json_body_bytes(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _extract_path(payload: Any, path: str) -> Any:
    current = payload
    for segment in path.split("."):
        if isinstance(current, list):
            if not segment.isdigit():
                return None
            index = int(segment)
            if index >= len(current):
                return None
            current = current[index]
            continue
        if not isinstance(current, dict):
            return None
        current = current.get(segment)
        if current is None:
            return None
    return current


def _slugify(value: str) -> str:
    cleaned = "".join(c.lower() if c.isalnum() else "_" for c in value).strip("_")
    return cleaned[:64] or "image"


def _build_output_path(
    output_dir: Path,
    file_stem: str,
    extension: str,
    size_spec: SizeSpec | None,
) -> Path:
    if size_spec is None:
        return output_dir / f"{file_stem}-default-AI生成.{extension}"
    return output_dir / f"{file_stem}-{size_spec.label}-AI生成.{extension}"


def _parse_size_spec(value: str) -> SizeSpec:
    label_part, separator, size_part = value.strip().partition(":")
    if not separator:
        raise ValueError("Invalid size spec. Expected format like label:1080x1080.")
    width_part, size_separator, height_part = size_part.lower().partition("x")
    if not size_separator:
        raise ValueError("Invalid size spec. Expected format like label:1080x1080.")
    width = int(width_part)
    height = int(height_part)
    if width <= 0 or height <= 0:
        raise ValueError("Size spec width and height must be positive integers.")
    safe_label = "".join(c.lower() if c.isalnum() or c in "._-" else "_" for c in label_part)
    safe_label = safe_label.strip("._-") or "size"
    return SizeSpec(label=safe_label, width=width, height=height)


def parse_size_specs(value: Any) -> list[SizeSpec]:
    if not value:
        return []
    if isinstance(value, SizeSpec):
        return [value]
    if isinstance(value, str):
        items = [item.strip() for item in value.split(",") if item.strip()]
        return [_parse_size_spec(item) for item in items]
    if isinstance(value, list):
        specs: list[SizeSpec] = []
        for item in value:
            if isinstance(item, SizeSpec):
                specs.append(item)
            elif isinstance(item, dict):
                label = str(item.get("label", "size"))
                width = int(item["width"])
                height = int(item["height"])
                specs.append(SizeSpec(label=label, width=width, height=height))
            else:
                specs.append(_parse_size_spec(str(item)))
        return specs
    raise ValueError("size_specs must be a comma-separated string, list, or SizeSpec.")


def _scale_size(size_spec: SizeSpec, scale: int) -> SizeSpec:
    safe_scale = max(1, scale)
    return SizeSpec(
        label=size_spec.label,
        width=size_spec.width * safe_scale,
        height=size_spec.height * safe_scale,
    )


def _jimeng_supports_size(size_spec: SizeSpec) -> bool:
    area = size_spec.width * size_spec.height
    ratio = size_spec.width / size_spec.height
    return (
        JIMENG_MIN_AREA <= area <= JIMENG_MAX_AREA
        and JIMENG_MIN_RATIO <= ratio <= JIMENG_MAX_RATIO
    )


def _resolve_jimeng_request_size(size_spec: SizeSpec) -> SizeSpec:
    if _jimeng_supports_size(size_spec):
        return size_spec
    scale = 1
    while True:
        scale += 1
        candidate = _scale_size(size_spec, scale)
        if candidate.width > 4096 or candidate.height > 4096:
            raise ValueError(
                "Requested size cannot be adapted for Jimeng within 4096x4096 limits. "
                f"requested={size_spec.width}x{size_spec.height}"
            )
        if _jimeng_supports_size(candidate):
            return candidate


def _load_image_base64_from_path(path: str) -> str:
    image_path = Path(path).expanduser()
    if not image_path.is_absolute():
        image_path = Path.cwd() / image_path
    if not image_path.exists():
        raise FileNotFoundError(f"Jimeng reference image file not found: {image_path}")
    return b64encode(image_path.read_bytes()).decode("utf-8")


def _resize_image_to_exact(image_path: Path, target_width: int, target_height: int) -> None:
    image_path.write_bytes(_resize_image_bytes_to_exact(image_path.read_bytes(), target_width, target_height))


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


@dataclass
class JimengConfig:
    generate_url: str
    req_key: str
    access_key_id: str
    secret_access_key: str
    security_token: str
    region: str
    service: str
    version: str
    submit_action: str
    result_action: str
    prompt_field: str
    task_id_path: str
    status_path: str
    done_status: str
    image_urls_path: str
    poll_interval_seconds: float
    max_poll_attempts: int
    request_timeout_seconds: int
    result_retry_attempts: int
    result_retry_delay_seconds: float
    output_file_extension: str
    submit_extra_payload: dict[str, Any]
    result_extra_payload: dict[str, Any]
    default_image_urls: list[str]
    app_preview_image_urls: list[str]
    app_preview_image_paths: list[str] = field(default_factory=list)
    size_specs: list[SizeSpec] = field(default_factory=list)
    logo_path: str = "logo.png"
    super_resolution_enabled: bool = False
    super_resolution_req_key: str = "jimeng_i2i_seed3_tilesr_cvtob"
    super_resolution_submit_action: str = "CVSync2AsyncSubmitTask"
    super_resolution_result_action: str = "CVSync2AsyncGetResult"
    super_resolution_resolution: str = "8k"
    super_resolution_scale: int = 100
    super_resolution_poll_interval_seconds: float = 3.0
    super_resolution_max_poll_attempts: int = 180
    super_resolution_result_extra_payload: dict[str, Any] = field(default_factory=dict)


class VolcengineSigner:
    algorithm = "HMAC-SHA256"

    def __init__(
        self,
        access_key_id: str,
        secret_access_key: str,
        region: str,
        service: str,
        security_token: str = "",
    ) -> None:
        self.access_key_id = access_key_id
        self.secret_access_key = secret_access_key
        self.region = region
        self.service = service
        self.security_token = security_token

    def _derive_signing_key(self, short_date: str) -> bytes:
        k_date = _hmac_sha256(self.secret_access_key.encode("utf-8"), short_date)
        k_region = hmac.new(k_date, self.region.encode("utf-8"), hashlib.sha256).digest()
        k_service = hmac.new(k_region, self.service.encode("utf-8"), hashlib.sha256).digest()
        return hmac.new(k_service, b"request", hashlib.sha256).digest()

    def sign_headers(
        self,
        method: str,
        url: str,
        body_bytes: bytes,
        headers: dict[str, str],
    ) -> dict[str, str]:
        parsed_url = urlparse(url)
        host = parsed_url.netloc
        now = datetime.now(timezone.utc)
        x_date = now.strftime("%Y%m%dT%H%M%SZ")
        short_date = x_date[:8]
        payload_hash = _sha256_hex_bytes(body_bytes)

        sign_headers = dict(headers)
        sign_headers["Host"] = host
        sign_headers["X-Date"] = x_date
        sign_headers["X-Content-Sha256"] = payload_hash
        if self.security_token:
            sign_headers["X-Security-Token"] = self.security_token

        canonical_headers_map = {
            key.lower(): _normalize_header_value(str(value))
            for key, value in sign_headers.items()
        }
        signed_header_names = sorted(canonical_headers_map.keys())
        canonical_headers = "".join(
            f"{name}:{canonical_headers_map[name]}\n" for name in signed_header_names
        )
        signed_headers = ";".join(signed_header_names)
        canonical_request = "\n".join(
            [
                method.upper(),
                _canonical_uri(parsed_url.path),
                _canonical_query_string(list(parse_qsl(parsed_url.query, keep_blank_values=True))),
                canonical_headers,
                signed_headers,
                payload_hash,
            ]
        )
        credential_scope = f"{short_date}/{self.region}/{self.service}/request"
        string_to_sign = "\n".join(
            [
                self.algorithm,
                x_date,
                credential_scope,
                _sha256_hex_text(canonical_request),
            ]
        )
        signature = hmac.new(
            self._derive_signing_key(short_date),
            string_to_sign.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        sign_headers["Authorization"] = (
            f"{self.algorithm} Credential={self.access_key_id}/{credential_scope}, "
            f"SignedHeaders={signed_headers}, Signature={signature}"
        )
        return sign_headers


class JimengImageGenerator:
    provider = "jimeng"

    def __init__(self, config: JimengConfig) -> None:
        self.config = config
        self.signer = VolcengineSigner(
            access_key_id=config.access_key_id,
            secret_access_key=config.secret_access_key,
            region=config.region,
            service=config.service,
            security_token=config.security_token,
        )

    def _build_submit_url(self) -> str:
        return f"{self.config.generate_url}?{urlencode({'Action': self.config.submit_action, 'Version': self.config.version})}"

    def _build_result_url(self) -> str:
        return f"{self.config.generate_url}?{urlencode({'Action': self.config.result_action, 'Version': self.config.version})}"

    def _build_super_resolution_submit_url(self) -> str:
        return f"{self.config.generate_url}?{urlencode({'Action': self.config.super_resolution_submit_action, 'Version': self.config.version})}"

    def _build_super_resolution_result_url(self) -> str:
        return f"{self.config.generate_url}?{urlencode({'Action': self.config.super_resolution_result_action, 'Version': self.config.version})}"

    def _post_json(self, url: str, payload: dict[str, Any]) -> dict[str, Any]:
        body_bytes = _json_body_bytes(payload)
        headers = self.signer.sign_headers(
            method="POST",
            url=url,
            body_bytes=body_bytes,
            headers={"Content-Type": "application/json"},
        )
        response = requests.post(
            url,
            headers=headers,
            data=body_bytes,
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
        return response.json()

    def _ensure_success_code(self, response_data: dict[str, Any], step: str) -> None:
        code = response_data.get("code")
        if code != 10000:
            message = response_data.get("message", "Unknown error")
            raise ValueError(f"{step} failed. code={code} message={message}")

    def _submit_task(
        self,
        prompt: str,
        image_urls: list[str],
        image_base64s: list[str],
        size_spec: SizeSpec | None = None,
    ) -> str:
        payload = dict(self.config.submit_extra_payload)
        payload["req_key"] = self.config.req_key
        payload[self.config.prompt_field] = prompt
        if size_spec is not None:
            payload["width"] = size_spec.width
            payload["height"] = size_spec.height
            payload["force_single"] = True
        if image_urls:
            payload["image_urls"] = image_urls
        if image_base64s:
            payload["binary_data_base64"] = image_base64s
        response_data = self._post_json(self._build_submit_url(), payload)
        self._ensure_success_code(response_data, "jimeng submit")
        task_id = _extract_path(response_data, self.config.task_id_path)
        if not task_id:
            raise ValueError("jimeng submit succeeded but task_id is missing")
        return str(task_id)

    def _poll_task(self, task_id: str) -> dict[str, Any]:
        transient_error_count = 0
        for _ in range(self.config.super_resolution_max_poll_attempts):
            payload = dict(self.config.result_extra_payload)
            payload["req_key"] = self.config.req_key
            payload["task_id"] = task_id
            if "req_json" in payload and not isinstance(payload["req_json"], str):
                payload["req_json"] = json.dumps(payload["req_json"], ensure_ascii=False)
            try:
                response_data = self._post_json(self._build_result_url(), payload)
                self._ensure_success_code(response_data, "jimeng result")
            except requests.HTTPError as exc:
                status_code = exc.response.status_code if exc.response is not None else 0
                if status_code >= 500 and transient_error_count < self.config.result_retry_attempts:
                    transient_error_count += 1
                    time.sleep(self.config.result_retry_delay_seconds)
                    continue
                raise
            except ValueError as exc:
                if (
                    "code=50500" in str(exc)
                    and transient_error_count < self.config.result_retry_attempts
                ):
                    transient_error_count += 1
                    time.sleep(self.config.result_retry_delay_seconds)
                    continue
                raise
            status = _extract_path(response_data, self.config.status_path)
            if status == self.config.done_status:
                return response_data
            time.sleep(self.config.poll_interval_seconds)
        raise TimeoutError(f"jimeng task polling timed out. task_id={task_id}")

    def _download_image(self, url: str, output_path: Path) -> None:
        output_path.write_bytes(self._download_image_bytes(url))

    def _download_image_bytes(self, url: str) -> bytes:
        response = requests.get(url, timeout=self.config.request_timeout_seconds)
        response.raise_for_status()
        return response.content

    def _submit_super_resolution_task(self, image_path: Path) -> str:
        image_base64 = b64encode(image_path.read_bytes()).decode("utf-8")
        payload = {
            "req_key": self.config.super_resolution_req_key,
            "binary_data_base64": [image_base64],
            "resolution": self.config.super_resolution_resolution,
            "scale": self.config.super_resolution_scale,
        }
        response_data = self._post_json(self._build_super_resolution_submit_url(), payload)
        self._ensure_success_code(response_data, "jimeng super resolution submit")
        task_id = _extract_path(response_data, self.config.task_id_path)
        if not task_id:
            raise ValueError("jimeng super resolution submit succeeded but task_id is missing")
        return str(task_id)

    def _poll_super_resolution_task(self, task_id: str) -> dict[str, Any]:
        transient_error_count = 0
        for _ in range(self.config.max_poll_attempts):
            payload = dict(self.config.super_resolution_result_extra_payload)
            payload["req_key"] = self.config.super_resolution_req_key
            payload["task_id"] = task_id
            if "req_json" in payload and not isinstance(payload["req_json"], str):
                payload["req_json"] = json.dumps(payload["req_json"], ensure_ascii=False)
            try:
                response_data = self._post_json(self._build_super_resolution_result_url(), payload)
                self._ensure_success_code(response_data, "jimeng super resolution result")
            except requests.HTTPError as exc:
                status_code = exc.response.status_code if exc.response is not None else 0
                if status_code >= 500 and transient_error_count < self.config.result_retry_attempts:
                    transient_error_count += 1
                    time.sleep(self.config.result_retry_delay_seconds)
                    continue
                raise
            except ValueError as exc:
                if (
                    "code=50500" in str(exc)
                    and transient_error_count < self.config.result_retry_attempts
                ):
                    transient_error_count += 1
                    time.sleep(self.config.result_retry_delay_seconds)
                    continue
                raise
            status = _extract_path(response_data, self.config.status_path)
            if status == self.config.done_status:
                return response_data
            time.sleep(self.config.super_resolution_poll_interval_seconds)
        raise TimeoutError(f"jimeng super resolution task polling timed out. task_id={task_id}")

    def _enhance_image_to_super_resolution(self, image_path: Path) -> dict[str, Any]:
        task_id = self._submit_super_resolution_task(image_path)
        result = self._poll_super_resolution_task(task_id)
        result_image_urls = _extract_path(result, self.config.image_urls_path)
        result_base64s = _extract_path(result, "data.binary_data_base64")
        enhanced_image_url = ""
        if isinstance(result_image_urls, list) and result_image_urls:
            enhanced_image_url = str(result_image_urls[0])
            self._download_image(enhanced_image_url, image_path)
        elif isinstance(result_base64s, list) and result_base64s:
            image_path.write_bytes(b64decode(str(result_base64s[0])))
        else:
            raise ValueError("jimeng super resolution returned no image content")
        return {
            "task_id": task_id,
            "image_url": enhanced_image_url,
            "resolution": self.config.super_resolution_resolution,
            "scale": self.config.super_resolution_scale,
        }

    def generate(self, prompt: CreativePrompt) -> GeneratedAsset:
        output_dir = Path(prompt.metadata.get("output_dir", "data/processed/material"))
        persist_mode = str(prompt.metadata.get("persist_mode", "disk")).strip().lower()
        if persist_mode != "memory":
            output_dir.mkdir(parents=True, exist_ok=True)
        file_stem = str(prompt.metadata.get("file_stem", _slugify(prompt.prompt)))
        extension = self.config.output_file_extension.strip(".")

        size_specs = parse_size_specs(prompt.metadata.get("size_specs")) or parse_size_specs(
            prompt.metadata.get("size_spec")
        ) or list(self.config.size_specs)
        image_urls: list[str] = []
        runtime_image_urls = prompt.metadata.get("image_urls")
        if isinstance(runtime_image_urls, list):
            image_urls.extend(str(item).strip() for item in runtime_image_urls if str(item).strip())
        reference_image_urls = list(dict.fromkeys(image_urls))
        image_base64s: list[str] = []
        generated_assets: list[dict[str, Any]] = []
        anchor_image_url = ""
        specs_to_generate = size_specs or [None]
        risk_notice = str(prompt.metadata.get("risk_notice") or "").strip()
        for index, size_spec in enumerate(specs_to_generate):
            final_prompt = prompt.prompt
            request_size = None
            if size_spec is not None:
                final_prompt = build_size_prompt(final_prompt, size_spec)
                request_size = _resolve_jimeng_request_size(size_spec)
            else:
                final_prompt = build_complete_text_instruction(final_prompt)
            final_prompt = build_phone_physics_instruction(final_prompt)

            carryover_image_urls = list(reference_image_urls)
            if anchor_image_url:
                carryover_image_urls.append(anchor_image_url)

            task_id = self._submit_task(
                final_prompt,
                carryover_image_urls,
                image_base64s,
                request_size,
            )
            result = self._poll_task(task_id)
            result_image_urls = _extract_path(result, self.config.image_urls_path)
            if not isinstance(result_image_urls, list) or not result_image_urls:
                raise ValueError("jimeng returned no image urls")
            image_url = str(result_image_urls[0])

            download_started_at = time.monotonic()
            image_bytes = self._download_image_bytes(image_url)
            download_elapsed_seconds = time.monotonic() - download_started_at
            output_path = _build_output_path(output_dir, file_stem, extension, size_spec)
            logger.info("Downloaded Jimeng image. filename=%s elapsed_seconds=%.2f", output_path.name, download_elapsed_seconds)
            super_resolution_metadata = None
            if self.config.super_resolution_enabled and persist_mode != "memory":
                output_path.write_bytes(image_bytes)
                super_resolution_metadata = self._enhance_image_to_super_resolution(output_path)
                image_bytes = output_path.read_bytes()
            if size_spec is not None:
                image_bytes = _resize_image_bytes_to_exact(image_bytes, size_spec.width, size_spec.height)
            if self.config.logo_path:
                image_bytes = overlay_logo_top_left(image_bytes, self.config.logo_path)
            image_bytes = overlay_risk_notice_top_right(image_bytes, risk_notice)
            if persist_mode != "memory":
                output_path.write_bytes(image_bytes)
            asset_uri = output_path.name if persist_mode == "memory" else str(output_path)

            metadata: dict[str, Any] = {
                "task_id": task_id,
                "image_url": image_url,
                "uri": asset_uri,
                "file_name": output_path.name,
                "prompt": final_prompt,
                "content_blob": image_bytes,
                "mime_type": "image/png",
            }
            if size_spec is not None:
                metadata["size"] = {
                    "label": size_spec.label,
                    "width": size_spec.width,
                    "height": size_spec.height,
                }
                metadata["request_size"] = {
                    "width": request_size.width,
                    "height": request_size.height,
                }
            if super_resolution_metadata is not None:
                metadata["super_resolution"] = super_resolution_metadata
            generated_assets.append(metadata)

            if index == 0:
                anchor_image_url = image_url

        first_asset = generated_assets[0]
        return GeneratedAsset(
            asset_type=prompt.asset_type,
            provider=self.provider,
            uri=str(first_asset["uri"]),
            metadata={
                "task_id": first_asset["task_id"],
                "image_url": first_asset["image_url"],
                "assets": generated_assets,
            },
        )
