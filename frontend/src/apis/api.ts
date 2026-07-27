import { AI_FEATURES_ENABLED, simulateAiDemoDelay } from "../constants/featureFlags";

// ─── API Base ──────────────────────────────────────────────────────────────────
export const apiBase = (import.meta as any).env?.VITE_API_BASE ?? "";

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${apiBase}${path}`, {
    headers: { "Content-Type": "application/json", ...(options?.headers ?? {}) },
    ...options,
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = body.detail ?? body.message ?? JSON.stringify(body);
    } catch {}
    throw new Error(`[${res.status}] ${detail}`);
  }
  return res.json();
}

const ASYNC_TASK_POLL_INTERVAL_MS = 5000;
const ASYNC_TASK_TIMEOUT_MS = 15 * 60 * 1000;

type AsyncTaskStatus = "queued" | "running" | "completed" | "failed";

type AsyncTaskResult<T> = {
  task_id: string;
  kind: string;
  status: AsyncTaskStatus;
  createdAt: string;
  startedAt?: string | null;
  finishedAt?: string | null;
  result?: T | null;
  error?: string | null;
};

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function waitForTaskResult<T>(taskId: string): Promise<T> {
  const startedAt = Date.now();
  while (true) {
    const task = await request<AsyncTaskResult<T>>(`/tasks/${taskId}`);
    if (task.status === "completed") {
      if (!task.result) {
        throw new Error("异步任务已完成，但未返回结果。");
      }
      return task.result;
    }
    if (task.status === "failed") {
      throw new Error(task.error || "异步任务执行失败。");
    }
    if (Date.now() - startedAt > ASYNC_TASK_TIMEOUT_MS) {
      throw new Error("异步任务等待超时，请稍后刷新页面查看结果或重试。");
    }
    await sleep(ASYNC_TASK_POLL_INTERVAL_MS);
  }
}

// ─── Domain Types ──────────────────────────────────────────────────────────────
export type HotdataRecord = {
  post_id: string;
  title?: string;
  summary?: string;
  platform?: string;
  market?: string;
  source_type?: string;
  source_platform?: string;
  source_url?: string;
  url?: string;
  hot_score?: number;
  source_content?: string;
  source_metadata?: Record<string, unknown>;
  hotspot_cn?: Record<string, string>;
  hotspot_cn_status?: string;
  creative_reference_elements?: {
    news_title?: string;
    social_title?: string;
    [key: string]: unknown;
  };
  ad_material_elements?: Record<string, unknown>;
  ad_material_elements_status?: string;
  ad_material_elements_cn?: Record<string, unknown>;
  ad_material_elements_cn_status?: string;
  [key: string]: unknown;
};

// ─── Hotdata API ───────────────────────────────────────────────────────────────
export type HotTopicKey =
  | "entertainment"
  | "sports"
  | "social_news"
  | "holiday"
  | "policy"
  | "consumption"
  | "finance"
  | "technology"
  | "livelihood";

export type GoogleTrendsCategoryKey = `google_category:${string}`;
export type TikTokCreativeCenterCategoryKey = `tiktok_category:${string}`;

export type FetchHotdataParams = {
  market?: string;
  days?: number;
  limit?: number;
  topic?: HotTopicKey | GoogleTrendsCategoryKey | TikTokCreativeCenterCategoryKey | null;
  platforms?: ("google" | "x" | "facebook" | "tiktok")[];
};

const DEFAULT_HOTDATA_LIMIT = 10;

export type FetchHotdataResult = {
  output_path: string;
  job_id: number;
  item_count: number;
  news_count?: number;
  social_count?: number;
  warnings?: string[];
  records?: HotdataRecord[];
  platform_outputs?: Record<string, Record<string, unknown>>;
};

export type HotdataRecordDetailResult = {
  record: HotdataRecord;
  warnings?: string[];
};

export type DeleteHotdataRecordsResult = {
  deletedPostIds: string[];
  deletedCount: number;
};

export type CreateHotdataSelectionParams = {
  market: string;
  items: Array<{ job_id: number; post_id: string }>;
};

export function fetchHotdata(params: FetchHotdataParams): Promise<FetchHotdataResult> {
  const market = String(params.market || "").trim().toLowerCase();
  if (!market) {
    throw new Error("请先选择市场。");
  }
  const countryByMarket: Record<string, string> = {
    ph: "PH",
    mx: "MX",
    pk: "PK",
    th: "TH",
    id: "ID",
  };
  const body: Record<string, unknown> = {
    market,
    country: countryByMarket[market],
    platforms: params.platforms,
    limit: params.limit ?? DEFAULT_HOTDATA_LIMIT,
    topic: params.topic || undefined,
  };
  if (params.days) {
    body.days = params.days;
  }
  return request<FetchHotdataResult>("/hotdata/fetch", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function createHotdataSelection(params: CreateHotdataSelectionParams): Promise<FetchHotdataResult> {
  return request<FetchHotdataResult>("/hotdata/selections", {
    method: "POST",
    body: JSON.stringify(params),
  });
}

// ─── Prompt API ────────────────────────────────────────────────────────────────
export type GeneratePromptsParams = {
  market: string;
  asset_type?: string;
  input_path: string;
  selected_post_ids?: string[];
};

export type GeneratePromptsResult = {
  output_path: string;
  prompt_job_id: number;
  prompt_count: number;
  prompts: Record<string, any>[];
};

export async function generatePrompts(params: GeneratePromptsParams): Promise<GeneratePromptsResult> {
  if (!AI_FEATURES_ENABLED) {
    return simulateAiDemoDelay();
  }
  const task = await request<AsyncTaskResult<GeneratePromptsResult>>("/prompts/generate-async", {
    method: "POST",
    body: JSON.stringify({
      market: params.market,
      asset_type: params.asset_type ?? "image",
      input_path: params.input_path,
      selected_post_ids: params.selected_post_ids,
    }),
  });
  return waitForTaskResult<GeneratePromptsResult>(task.task_id);
}

export type SavePromptsParams = {
  prompt_job_id: number;
  prompts: Record<string, unknown>[];
};

export function savePrompts(params: SavePromptsParams): Promise<GeneratePromptsResult> {
  return request<GeneratePromptsResult>("/prompts/save", {
    method: "POST",
    body: JSON.stringify(params),
  });
}

// ─── Assets API ────────────────────────────────────────────────────────────────
export type GenerateAssetsParams = {
  prompts_json_path: string;
  provider?: string;
  prompt_indices?: number[];
};

export type GenerateAssetsResult = {
  provider: string;
  output_dir: string;
  asset_job_id: number;
  generated_files: string[];
  assets: Record<string, any>[];
};

export type StoredRun = {
  id: string;
  jobId: number;
  kind: "combined" | "news" | "social" | "ai_public";
  createdAt: string;
  market: string;
  outputPath: string;
  itemCount: number;
  newsCount?: number;
  socialCount?: number;
  topic?: HotTopicKey | GoogleTrendsCategoryKey | TikTokCreativeCenterCategoryKey | null;
  warnings?: string[];
  selectedPostIds?: string[];
  activePostId?: string | null;
  records: HotdataRecord[];
};

export type PromptRun = {
  jobId: number;
  createdAt: string;
  market: string;
  inputRef?: string | null;
  outputPath: string;
  prompts: Record<string, any>[];
  selectedPromptIndices: number[];
};

export type AssetRun = {
  jobId: number;
  createdAt: string;
  provider: string;
  promptsRef?: string | null;
  outputDir: string;
  files: string[];
  assets: Record<string, any>[];
  errorMessage?: string | null;
};

export type AppStateSnapshot = {
  runs: StoredRun[];
  latestPromptRun: PromptRun | null;
  latestAssetRun: AssetRun | null;
};

export type HotdataRunsPage = {
  items: StoredRun[];
  total: number;
  page: number;
  pageSize: number;
};

export async function generateAssets(params: GenerateAssetsParams): Promise<GenerateAssetsResult> {
  if (!AI_FEATURES_ENABLED) {
    return simulateAiDemoDelay();
  }
  const task = await request<AsyncTaskResult<GenerateAssetsResult>>("/assets/generate-async", {
    method: "POST",
    body: JSON.stringify({
      prompts_json_path: params.prompts_json_path,
      provider: params.provider ?? "gemini-3.1-flash-image-preview",
      prompt_indices: params.prompt_indices,
    }),
  });
  return waitForTaskResult<GenerateAssetsResult>(task.task_id);
}

export function fetchAppState(): Promise<AppStateSnapshot> {
  return request<AppStateSnapshot>("/app/state");
}

export type FetchHotdataRunsParams = {
  page?: number;
  page_size?: number;
  source_platform?: string;
  freshness_label?: string;
  ad_fit_label?: string;
  content_type?: string;
  market_tag?: string;
  risk_level?: string;
  start_time?: string;
  end_time?: string;
  keyword?: string;
  sort_by?: string;
  sort_order?: "asc" | "desc";
};

export function fetchHotdataRuns(params: FetchHotdataRunsParams = {}): Promise<HotdataRunsPage> {
  const query = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== "") {
      query.set(key, String(value));
    }
  });
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return request<HotdataRunsPage>(`/hotdata/jobs${suffix}`);
}

export function fetchHotdataJob(jobId: number): Promise<FetchHotdataResult> {
  return request<FetchHotdataResult>(`/hotdata/jobs/${jobId}`);
}

export function fetchHotdataRecordDetail(jobId: number, postId: string): Promise<HotdataRecordDetailResult> {
  return request<HotdataRecordDetailResult>(`/hotdata/jobs/${jobId}/records/${encodeURIComponent(postId)}`);
}

export function updateHotdataRunState(jobId: number, payload: {
  selectedPostIds?: string[];
  activePostId?: string | null;
  explicitStatusByPostId?: Record<string, string>;
}): Promise<FetchHotdataResult> {
  return request<FetchHotdataResult>(`/hotdata/jobs/${jobId}/state`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function deleteHotdataRecords(jobId: number, postIds: string[]): Promise<DeleteHotdataRecordsResult> {
  return request<DeleteHotdataRecordsResult>(`/hotdata/jobs/${jobId}/records/delete`, {
    method: "POST",
    body: JSON.stringify({ postIds }),
  });
}

export function updatePromptRunState(jobId: number, payload: {
  selectedPromptIndices: number[];
}): Promise<GeneratePromptsResult> {
  return request<GeneratePromptsResult>(`/prompt-jobs/${jobId}/state`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}
