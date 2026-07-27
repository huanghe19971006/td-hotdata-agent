from pydantic import BaseModel, Field


class FetchHotdataRequest(BaseModel):
    market: str = Field(default="ph")
    country: str | None = None
    platforms: list[str] = Field(default_factory=list)
    topic: str | None = None
    days: int = Field(default=14, ge=1, le=90)
    limit: int = Field(default=10, ge=1, le=50)
    output_path: str | None = None


class FetchHotdataResponse(BaseModel):
    output_path: str
    job_id: int
    item_count: int
    news_count: int = 0
    social_count: int = 0
    records: list[dict]
    warnings: list[str] = Field(default_factory=list)
    enrichmentTask: dict = Field(default_factory=dict)
    platform_outputs: dict[str, dict] = Field(default_factory=dict)


class HotdataRecordDetailResponse(BaseModel):
    record: dict
    warnings: list[str] = Field(default_factory=list)


class HotdataSelectionItem(BaseModel):
    job_id: int
    post_id: str


class CreateHotdataSelectionRequest(BaseModel):
    market: str = Field(default="ph")
    items: list[HotdataSelectionItem] = Field(default_factory=list)


class DeleteHotdataRecordsRequest(BaseModel):
    postIds: list[str] = Field(default_factory=list)


class DeleteHotdataRecordsResponse(BaseModel):
    deletedPostIds: list[str] = Field(default_factory=list)
    deletedCount: int = 0


class GeneratePromptsRequest(BaseModel):
    market: str = Field(default="ph")
    asset_type: str = Field(default="image")
    input_path: str
    selected_post_ids: list[str] | None = None
    output_path: str | None = None


class GeneratePromptsResponse(BaseModel):
    output_path: str
    prompt_job_id: int
    prompt_count: int = 0
    prompts: list[dict] = Field(default_factory=list)


class SavePromptsRequest(BaseModel):
    prompt_job_id: int
    prompts: list[dict]


class AssetGenerateRequest(BaseModel):
    prompts_json_path: str
    provider: str | None = None
    prompt_indices: list[int] | None = None


class AssetGenerateResponse(BaseModel):
    provider: str
    output_dir: str
    asset_job_id: int
    generated_count: int
    generated_files: list[str]
    assets: list[dict] = Field(default_factory=list)


class AsyncTaskSubmitResponse(BaseModel):
    task_id: str
    kind: str
    status: str
    createdAt: str
    startedAt: str | None = None
    finishedAt: str | None = None


class AsyncTaskStatusResponse(AsyncTaskSubmitResponse):
    result: dict | None = None
    error: str | None = None


class StoredRunResponse(BaseModel):
    id: str
    jobId: int
    kind: str
    createdAt: str
    market: str
    topic: str | None = None
    outputPath: str
    itemCount: int
    newsCount: int | None = None
    socialCount: int | None = None
    warnings: list[str] = Field(default_factory=list)
    enrichmentTask: dict = Field(default_factory=dict)
    selectedPostIds: list[str] = Field(default_factory=list)
    activePostId: str | None = None
    records: list[dict] = Field(default_factory=list)


class HotdataJobsPageResponse(BaseModel):
    items: list[StoredRunResponse] = Field(default_factory=list)
    total: int = 0
    page: int = 1
    pageSize: int = 10


class PromptRunResponse(BaseModel):
    jobId: int
    createdAt: str
    market: str
    inputRef: str | None = None
    outputPath: str
    prompts: list[dict] = Field(default_factory=list)
    selectedPromptIndices: list[int] = Field(default_factory=list)


class AssetRunResponse(BaseModel):
    jobId: int
    createdAt: str
    provider: str
    promptsRef: str | None = None
    outputDir: str
    files: list[str] = Field(default_factory=list)
    assets: list[dict] = Field(default_factory=list)
    errorMessage: str | None = None


class AppStateResponse(BaseModel):
    runs: list[StoredRunResponse] = Field(default_factory=list)
    latestPromptRun: PromptRunResponse | None = None
    latestAssetRun: AssetRunResponse | None = None


class HotdataRunStateRequest(BaseModel):
    selectedPostIds: list[str] | None = None
    activePostId: str | None = None
    explicitStatusByPostId: dict[str, str] | None = None


class PromptRunStateRequest(BaseModel):
    selectedPromptIndices: list[int] = Field(default_factory=list)
