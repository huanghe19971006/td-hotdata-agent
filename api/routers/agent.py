import logging

from fastapi import APIRouter, HTTPException

from api.errors import bad_request
from api.schemas.model import (
    AppStateResponse,
    AssetGenerateRequest,
    AssetGenerateResponse,
    AsyncTaskStatusResponse,
    AsyncTaskSubmitResponse,
    CreateHotdataSelectionRequest,
    DeleteHotdataRecordsRequest,
    DeleteHotdataRecordsResponse,
    FetchHotdataRequest,
    FetchHotdataResponse,
    HotdataRecordDetailResponse,
    GeneratePromptsRequest,
    GeneratePromptsResponse,
    HotdataJobsPageResponse,
    HotdataRunStateRequest,
    PromptRunStateRequest,
    SavePromptsRequest,
)
from config.settings import FeatureConfig, ProviderConfig
from core.db.repository import (
    create_hotdata_selection_job,
    get_hotdata_job,
    get_hotdata_record,
    get_latest_hotdata_job,
    get_latest_prompt_run,
    hard_delete_hotdata_records,
    list_hotdata_jobs_page,
    list_recent_hotdata_jobs,
    replace_hotdata_record,
    resolve_hotdata_records,
    resolve_prompt_records,
    update_hotdata_record_statuses,
    update_prompt_job_ui_state,
)
from core.services.async_task_service import get_async_task, submit_async_task
from core.services.hotdata_service import fetch_hotdata_job
from core.workflows.ad_materials import (
    ensure_record_ad_material_elements,
    ensure_record_ad_material_elements_chinese,
)
from core.workflows.hotspot_job_enrichment import enrich_hotspot_for_job_records


router = APIRouter(tags=["agent"])
logger = logging.getLogger(__name__)


@router.get("/app/state", response_model=AppStateResponse)
def get_app_state() -> AppStateResponse:
    latest_run = get_latest_hotdata_job()
    return AppStateResponse(
        runs=[latest_run] if latest_run else [],
        latestPromptRun=get_latest_prompt_run(),
        latestAssetRun=None,
    )


@router.get("/hotdata/jobs", response_model=HotdataJobsPageResponse)
def list_hotdata_runs(
    page: int = 1,
    page_size: int = 10,
    source_platform: str | None = None,
    freshness_label: str | None = None,
    ad_fit_label: str | None = None,
    content_type: str | None = None,
    market_tag: str | None = None,
    risk_level: str | None = None,
    start_time: str | None = None,
    end_time: str | None = None,
    keyword: str | None = None,
    sort_by: str | None = None,
    sort_order: str | None = None,
) -> dict:
    return list_hotdata_jobs_page(
        page=page,
        page_size=page_size,
        source_platform=source_platform,
        freshness_label=freshness_label,
        ad_fit_label=ad_fit_label,
        content_type=content_type,
        market_tag=market_tag,
        risk_level=risk_level,
        start_time=start_time,
        end_time=end_time,
        keyword=keyword,
        sort_by=sort_by,
        sort_order=sort_order,
    )


@router.post("/hotdata/jobs/{job_id}/state", response_model=FetchHotdataResponse)
def update_hotdata_run_state(job_id: int, request: HotdataRunStateRequest) -> FetchHotdataResponse:
    records = update_hotdata_record_statuses(
        job_id,
        selected_post_ids=request.selectedPostIds,
        active_post_id=request.activePostId,
        explicit_status_by_post_id=request.explicitStatusByPostId,
    )
    matching_run = get_hotdata_job(job_id)
    if not matching_run:
        raise HTTPException(status_code=404, detail="Hotdata job not found")
    matching_run["records"] = records
    return FetchHotdataResponse(
        output_path=matching_run["outputPath"],
        job_id=matching_run["jobId"],
        item_count=matching_run["itemCount"],
        news_count=matching_run.get("newsCount") or 0,
        social_count=matching_run.get("socialCount") or 0,
        records=matching_run["records"],
        warnings=matching_run.get("warnings", []),
        enrichmentTask=matching_run.get("enrichmentTask") or {},
    )


@router.get("/hotdata/jobs/{job_id}", response_model=FetchHotdataResponse)
def get_hotdata_run(job_id: int) -> FetchHotdataResponse:
    run = get_hotdata_job(job_id)
    if not run:
        raise HTTPException(status_code=404, detail="Hotdata job not found")
    return FetchHotdataResponse(
        output_path=run["outputPath"],
        job_id=run["jobId"],
        item_count=run["itemCount"],
        news_count=run.get("newsCount") or 0,
        social_count=run.get("socialCount") or 0,
        records=run["records"],
        warnings=run.get("warnings", []),
        enrichmentTask=run.get("enrichmentTask") or {},
    )


@router.get("/hotdata/jobs/{job_id}/records/{post_id}", response_model=HotdataRecordDetailResponse)
def get_hotdata_record_detail(job_id: int, post_id: str) -> HotdataRecordDetailResponse:
    run = get_hotdata_job(job_id)
    if not run:
        raise HTTPException(status_code=404, detail="Hotdata job not found")
    record = get_hotdata_record(job_id, post_id)
    if not record:
        raise HTTPException(status_code=404, detail="Hotdata record not found")

    warnings: list[str] = []
    hotspot_status = str(record.get("hotspot_cn_status") or "").strip().lower()
    if not record.get("hotspot_cn") or hotspot_status == "failed" or record.get("hotspot_enrichment_fallback"):
        try:
            enriched_records, hotspot_warnings = enrich_hotspot_for_job_records([record], run["market"])
            record = enriched_records[0]
            warnings.extend(hotspot_warnings)
        except Exception as exc:
            logger.exception("Hotspot lazy enrichment failed. job_id=%s post_id=%s", job_id, post_id)
            warnings.append(f"hotspot enrichment failed: {exc}")
    try:
        record, element_warnings = ensure_record_ad_material_elements_chinese(record, run["market"])
        warnings.extend(element_warnings)
    except Exception as exc:
        logger.exception("Ad material lazy enrichment failed. job_id=%s post_id=%s", job_id, post_id)
        warnings.append(f"ad material enrichment failed: {exc}")

    replace_hotdata_record(job_id, post_id, record, run["market"])
    return HotdataRecordDetailResponse(record=record, warnings=warnings)


@router.post("/hotdata/selections", response_model=FetchHotdataResponse)
def create_hotdata_selection(request: CreateHotdataSelectionRequest) -> FetchHotdataResponse:
    try:
        run = create_hotdata_selection_job(
            market=request.market,
            items=[
                item.model_dump() if hasattr(item, "model_dump") else item.dict()
                for item in request.items
            ],
        )
    except ValueError as exc:
        raise bad_request(str(exc)) from exc
    except Exception as exc:
        logger.exception("Hotdata selection creation failed.")
        raise HTTPException(status_code=500, detail=f"Hotdata selection creation failed: {exc}") from exc
    return FetchHotdataResponse(
        output_path=run["outputPath"],
        job_id=run["jobId"],
        item_count=run["itemCount"],
        news_count=run.get("newsCount") or 0,
        social_count=run.get("socialCount") or 0,
        records=run["records"],
        warnings=run.get("warnings", []),
        enrichmentTask=run.get("enrichmentTask") or {},
    )


@router.post("/hotdata/jobs/{job_id}/records/delete", response_model=DeleteHotdataRecordsResponse)
def delete_hotdata_records(job_id: int, request: DeleteHotdataRecordsRequest) -> DeleteHotdataRecordsResponse:
    run = get_hotdata_job(job_id)
    if not run:
        raise HTTPException(status_code=404, detail="Hotdata job not found")
    result = hard_delete_hotdata_records(job_id, request.postIds)
    return DeleteHotdataRecordsResponse(
        deletedPostIds=result.get("deletedPostIds") or [],
        deletedCount=int(result.get("deletedCount") or 0),
    )


@router.post("/prompt-jobs/{job_id}/state", response_model=GeneratePromptsResponse)
def update_prompt_run_state(job_id: int, request: PromptRunStateRequest) -> GeneratePromptsResponse:
    update_prompt_job_ui_state(job_id, selected_prompt_indices=request.selectedPromptIndices)
    prompt_run = get_latest_prompt_run()
    if not prompt_run or int(prompt_run["jobId"]) != job_id:
        raise HTTPException(status_code=404, detail="Prompt job not found")
    return GeneratePromptsResponse(
        output_path=prompt_run["outputPath"],
        prompt_job_id=prompt_run["jobId"],
        prompt_count=len(prompt_run["prompts"]),
        prompts=prompt_run["prompts"],
    )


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


@router.post("/hotdata/fetch", response_model=FetchHotdataResponse)
def fetch_hotdata(request: FetchHotdataRequest) -> FetchHotdataResponse:
    try:
        result = fetch_hotdata_job(request)
    except (ValueError, FileNotFoundError, RuntimeError) as exc:
        raise bad_request(str(exc)) from exc
    except Exception as exc:
        logger.exception("Hotdata fetch failed.")
        raise HTTPException(status_code=500, detail=f"Hotdata fetch failed: {exc}") from exc
    return FetchHotdataResponse(
        output_path=result.output_path,
        job_id=result.job_id,
        item_count=result.item_count,
        news_count=result.news_count,
        social_count=result.social_count,
        records=result.records,
        warnings=result.warnings,
        enrichmentTask=result.enrichment_task,
        platform_outputs=result.platform_outputs,
    )

@router.post("/prompts/generate", response_model=GeneratePromptsResponse)
def generate_prompts(request: GeneratePromptsRequest) -> GeneratePromptsResponse:
    _ensure_ai_features_enabled()
    return _generate_prompts(request)


@router.post("/prompts/generate-async", response_model=AsyncTaskSubmitResponse)
def generate_prompts_async(request: GeneratePromptsRequest) -> AsyncTaskSubmitResponse:
    _ensure_ai_features_enabled()
    task = submit_async_task("prompts.generate", lambda: _generate_prompts(request))
    return AsyncTaskSubmitResponse(**task)


@router.get("/tasks/{task_id}", response_model=AsyncTaskStatusResponse)
def get_task_status(task_id: str) -> AsyncTaskStatusResponse:
    task = get_async_task(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Async task not found.")
    return AsyncTaskStatusResponse(**task)


def _generate_prompts(request: GeneratePromptsRequest) -> GeneratePromptsResponse:
    if request.asset_type != "image":
        raise bad_request(f"Unsupported asset_type: {request.asset_type}")

    from core.workflows.generate_prompts import generate_image_prompts_records

    try:
        records = resolve_hotdata_records(request.input_path)
        if records is None:
            raise ValueError("Prompt generation now expects a hotdata DB reference like db://hotdata-jobs/{id}.")
        job_id_str = request.input_path.rsplit("/", 1)[-1]
        hotdata_job_id = int(job_id_str)
        if request.selected_post_ids:
            selected_post_ids = {str(post_id) for post_id in request.selected_post_ids if str(post_id).strip()}
            records = [record for record in records if str(record.get("post_id") or "") in selected_post_ids]
            if not records:
                raise ValueError("No hotdata records matched selected_post_ids for prompt generation.")
        hydrated_records: list[dict] = []
        for record in records:
            hydrated = ensure_record_ad_material_elements(record, request.market)
            replace_hotdata_record(
                hotdata_job_id,
                str(hydrated.get("post_id") or ""),
                hydrated,
                request.market,
            )
            hydrated_records.append(hydrated)
        prompt_job_id, prompts, output_path = generate_image_prompts_records(
            input_ref=request.input_path,
            records=hydrated_records,
            market=request.market,
        )
    except (FileNotFoundError, ValueError) as exc:
        raise bad_request(f"Prompt generation input error: {exc}") from exc
    except Exception as exc:
        logger.exception("Prompt generation failed.")
        message = str(exc) or type(exc).__name__
        if _is_transient_llm_error(exc):
            raise HTTPException(
                status_code=503,
                detail=(
                    "Prompt generation failed because the LLM service is temporarily unavailable. "
                    f"Please retry. Reason: {message}"
                ),
            ) from exc
        raise HTTPException(status_code=500, detail=f"Prompt generation failed: {message}") from exc
    return GeneratePromptsResponse(
        output_path=str(output_path),
        prompt_job_id=prompt_job_id,
        prompt_count=len(prompts),
        prompts=prompts,
    )


@router.post("/prompts/save", response_model=GeneratePromptsResponse)
def save_prompts(request: SavePromptsRequest) -> GeneratePromptsResponse:
    from core.db.repository import make_prompt_job_ref, replace_prompt_records

    replace_prompt_records(request.prompt_job_id, request.prompts)
    return GeneratePromptsResponse(
        output_path=make_prompt_job_ref(request.prompt_job_id),
        prompt_job_id=request.prompt_job_id,
        prompt_count=len(request.prompts),
        prompts=request.prompts,
    )


@router.post("/assets/generate", response_model=AssetGenerateResponse)
def generate_assets(request: AssetGenerateRequest) -> AssetGenerateResponse:
    _ensure_ai_features_enabled()
    return _generate_assets(request)


@router.post("/assets/generate-async", response_model=AsyncTaskSubmitResponse)
def generate_assets_async(request: AssetGenerateRequest) -> AsyncTaskSubmitResponse:
    _ensure_ai_features_enabled()
    task = submit_async_task("assets.generate", lambda: _generate_assets(request))
    return AsyncTaskSubmitResponse(**task)


def _ensure_ai_features_enabled() -> None:
    if not FeatureConfig.AI_FEATURES_ENABLED:
        raise HTTPException(status_code=403, detail="当前演示环境缺少 AI key，未实际调用大模型。")


def _generate_assets(request: AssetGenerateRequest) -> AssetGenerateResponse:
    provider = request.provider or ProviderConfig.DEFAULT_IMAGE_PROVIDER
    try:
        from core.workflows.generate_assets import generate_images_from_prompt_records

        records = resolve_prompt_records(request.prompts_json_path)
        if records is None:
            raise ValueError("Asset generation now expects a prompt DB reference like db://prompt-jobs/{id}.")
        asset_job_id, assets = generate_images_from_prompt_records(
            prompts_ref=request.prompts_json_path,
            records=records,
            provider=provider,
            prompt_indices=request.prompt_indices,
        )
    except Exception as exc:
        logger.exception(
            "Asset generation failed. provider=%s prompts_json_path=%s prompt_indices=%s",
            provider,
            request.prompts_json_path,
            request.prompt_indices,
        )
        raise bad_request(str(exc)) from exc
    return AssetGenerateResponse(
        provider=provider,
        output_dir="indexeddb://generated-assets",
        asset_job_id=asset_job_id,
        generated_count=len(assets),
        generated_files=[asset["url"] for asset in assets],
        assets=assets,
    )
