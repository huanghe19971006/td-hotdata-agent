from __future__ import annotations

from typing import Iterable

from core.domain.hotdata import HotdataRecord
from core.workflows.hotspot_enrichment import enrich_hotspot_records


def enrich_hotspot_for_job_records(records: Iterable[HotdataRecord], market: str) -> tuple[list[HotdataRecord], list[str]]:
    record_list = [dict(record) for record in records]
    if not record_list:
        return record_list, []
    enriched_records, warnings = enrich_hotspot_records(record_list, market=market)
    for record in enriched_records:
        record["hotspot_cn_status"] = "completed" if record.get("hotspot_cn") else "failed"
    return enriched_records, warnings
