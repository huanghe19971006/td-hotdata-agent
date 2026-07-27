from __future__ import annotations

from typing import Any, Literal


EnrichmentMode = Literal["grounded", "llm_only"]


def _text(value: Any) -> str:
    return str(value or "").strip()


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


def hotspot_enrichment_mode(record: dict[str, Any]) -> EnrichmentMode:
    platform = _text(record.get("source_platform") or record.get("platform")).lower()
    if platform in {"facebook", "x"}:
        return "grounded"
    if platform == "tiktok":
        return "llm_only"
    if platform == "google" and not (_text(record.get("summary")) and _source_evidence(record)):
        return "grounded"
    return "llm_only"


def should_ground_hotspot_record(record: dict[str, Any]) -> bool:
    return hotspot_enrichment_mode(record) == "grounded"
