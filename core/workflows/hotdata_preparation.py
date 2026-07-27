from __future__ import annotations

from typing import Iterable

from core.domain.hotdata import HotdataRecord, normalize_hotdata_record
from core.processing.record_labels import annotate_record_labels


def prepare_record_for_fast_fetch(record: HotdataRecord) -> HotdataRecord:
    prepared = normalize_hotdata_record(dict(record))
    is_facebook_ai_public = (
        str(prepared.get("source_type") or "").strip().lower() == "ai_public"
        and str(prepared.get("source_platform") or prepared.get("platform") or "").strip().lower() == "facebook"
    )
    if not is_facebook_ai_public:
        prepared.pop("hotspot_cn", None)
        prepared.pop("ad_material_elements", None)
        prepared.pop("ad_material_elements_cn", None)
        prepared["hotspot_cn_status"] = "pending"
        prepared["ad_material_elements_status"] = "pending"
        prepared["ad_material_elements_cn_status"] = "pending"
        prepared["production_status"] = "pending"
    else:
        prepared["hotspot_cn_status"] = "completed" if prepared.get("hotspot_cn") else "pending"
        prepared["ad_material_elements_status"] = "completed" if prepared.get("ad_material_elements") else "pending"
        prepared["ad_material_elements_cn_status"] = "completed" if prepared.get("ad_material_elements_cn") else "pending"
        prepared["production_status"] = "elements_generated" if prepared.get("ad_material_elements") else "pending"
    return annotate_record_labels(prepared, str(prepared.get("market") or "ph"))


def prepare_records_for_fast_fetch(records: Iterable[HotdataRecord]) -> list[HotdataRecord]:
    return [prepare_record_for_fast_fetch(record) for record in records]
