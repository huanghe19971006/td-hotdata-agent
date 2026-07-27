import json
import re
from typing import Any


SCHEMA_DEFAULTS: dict[str, str] = {
    "market": "unknown",
    "hot_keyword": "unknown",
    "context": "unknown",
    "emotion": "unknown",
    "target_group": "unknown",
    "demand_type": "unknown",
    "pain_point": "unknown",
    "hot_time_window": "unknown",
    "language_tone": "unknown",
    "convert_incentive": "unknown",
    "content_form": "unknown",
    "user_budget_level": "unknown",
    "taboo_keyword": "unknown",
    "spread_motivation": "unknown",
}

TRAILING_COMMA_RE = re.compile(r",\s*([}\]])")
MISSING_COMMA_BEFORE_KEY_RE = re.compile(r'(["}\]0-9])(\s*\n\s*)(?=")')
MISSING_COMMA_AFTER_LITERAL_RE = re.compile(r"\b(true|false|null)(\s*\n\s*)(?=\")")


def _extract_balanced_json(text: str) -> str | None:
    start = -1
    opening = ""
    closing = ""
    depth = 0
    in_string = False
    escaped = False

    for index, char in enumerate(text):
        if start == -1:
            if char not in "{[":
                continue
            start = index
            opening = char
            closing = "}" if char == "{" else "]"
            depth = 1
            continue

        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue

        if char == '"':
            in_string = True
            continue
        if char == opening:
            depth += 1
            continue
        if char == closing:
            depth -= 1
            if depth == 0:
                return text[start : index + 1]

    return None


def _repair_json_text(text: str) -> str:
    repaired = text.strip()
    if repaired.startswith("```"):
        lines = [line for line in repaired.splitlines() if not line.strip().startswith("```")]
        repaired = "\n".join(lines).strip()

    repaired = TRAILING_COMMA_RE.sub(r"\1", repaired)
    repaired = MISSING_COMMA_AFTER_LITERAL_RE.sub(r"\1,\2", repaired)
    repaired = MISSING_COMMA_BEFORE_KEY_RE.sub(r"\1,\2", repaired)
    return repaired


def safe_json_parse(text: str) -> dict[str, Any]:
    text = (text or "").strip()
    if not text:
        raise ValueError("Empty model response")

    candidates: list[str] = [text]
    extracted = _extract_balanced_json(text)
    if extracted and extracted != text:
        candidates.append(extracted)
    candidates.extend(_repair_json_text(candidate) for candidate in list(candidates))

    last_error: Exception | None = None
    for candidate in candidates:
        if not candidate:
            continue
        try:
            data = json.loads(candidate)
            if isinstance(data, dict):
                return data
            raise ValueError("Model response JSON is not an object")
        except (json.JSONDecodeError, ValueError) as exc:
            last_error = exc

    if extracted is None:
        raise ValueError("Model response is not valid JSON object (possibly truncated)")

    raise ValueError(f"Model response is not valid JSON object: {last_error}")


def normalize_ad_elements(data: dict[str, Any], market_code: str) -> dict[str, Any]:
    normalized: dict[str, Any] = {}
    for key, default_value in SCHEMA_DEFAULTS.items():
        value = data.get(key, default_value)
        if value is None or (isinstance(value, str) and not value.strip()):
            normalized[key] = default_value
        else:
            normalized[key] = value

    normalized["market"] = market_code
    return normalized
