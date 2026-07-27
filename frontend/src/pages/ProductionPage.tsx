import { useEffect, useMemo, useState } from "react";
import {
  Button as AntButton,
  DatePicker,
  Empty,
  Form,
  Input as AntInput,
  message,
  Modal,
  Select,
  Space,
  Table,
  Tag,
  Tooltip,
  Typography,
} from "antd";
import type { ColumnsType } from "antd/es/table";
import { FileText, Image, Loader2, Play, Trash2, TrendingUp } from "lucide-react";
import {
  createHotdataSelection,
  deleteHotdataRecords,
  fetchAppState,
  fetchHotdataJob,
  fetchHotdata,
  fetchHotdataRecordDetail,
  fetchHotdataRuns,
  generateAssets,
  type FetchHotdataParams,
  type FetchHotdataRunsParams,
  type GeneratePromptsResult,
  type HotdataRecord,
} from "../apis/api";
import type { AppState, DataSource, StoredRun } from "../types/index";
import { cacheAssetRun, clearPersistedAssetRun } from "../utils/browserAssetCache";
import {
  adFitLabelOf,
  adFitReasonOf,
  cardTitle,
  contentTypeOf,
  formatDate,
  freshnessLabelOf,
  freshnessReasonOf,
  googleApproxTrafficOf,
  googleApproxTrafficValueOf,
  isHotspotTranslationLoading,
  isGoogleTrendRecord,
  isXTrendRecord,
  kindLabel,
  marketTagOf,
  recordHotspotCn,
  riskLevelOf,
  RISK_LABELS,
  riskReasonOf,
  sourcePlatformLabelOf,
  sourceSiteNameOf,
  textValue,
  tiktokPostsViewsOf,
  xTweetCountLabelOf,
  xTweetCountValueOf,
  hotspotTimeOf,
} from "../utils/hotdata";
import { HotspotDetailDrawer, type DrawerTabKey } from "../components/HotspotDetailDrawer";
import { useHotspotDrawerController } from "../hooks/useHotspotDrawerController";
import {
  AD_FIT_FILTER_OPTIONS,
  CONTENT_TYPE_FILTER_OPTIONS,
  FRESHNESS_FILTER_OPTIONS,
  MARKET_TAG_FILTER_OPTIONS,
  SOURCE_PLATFORM_FILTER_OPTIONS,
} from "../constants/hotdata";
import { GOOGLE_TRENDS_CATEGORIES, GOOGLE_TRENDS_CATEGORY_PREFIX } from "../constants/googleTrendsCategories";
import { TIKTOK_CREATIVE_CENTER_CATEGORIES, TIKTOK_CREATIVE_CENTER_CATEGORY_PREFIX } from "../constants/tiktokCreativeCenterCategories";
import { DEFAULT_IMAGE_PROVIDER, IMAGE_PROVIDER_OPTIONS, imageGenerationErrorMessage } from "../constants/imageProviders";

type HistoricalRecord = HotdataRecord & { _run: StoredRun };
const { RangePicker } = DatePicker;

const MARKET_OPTIONS = [
  { value: "ph", label: "菲律宾 PH" },
  { value: "mx", label: "墨西哥 MX" },
  { value: "pk", label: "巴基斯坦 PK" },
  { value: "th", label: "泰国 TH" },
  { value: "id", label: "印尼 ID" },
];

const DATA_SOURCE_OPTIONS = [
  { value: "google", label: "Google" },
  { value: "x", label: "X" },
  { value: "facebook", label: "Facebook" },
  { value: "tiktok", label: "TikTok" },
];

const GENERAL_LOOKBACK_DAY_OPTIONS = [
  { value: 1, label: "今天" },
  { value: 3, label: "近三天" },
  { value: 7, label: "近七天" },
  { value: 14, label: "近14天" },
  { value: 30, label: "近一个月" },
];

const GOOGLE_LOOKBACK_DAY_OPTIONS = [
  { value: 1, label: "今天" },
  { value: 3, label: "近三天" },
  { value: 7, label: "近七天" },
];

const TIKTOK_LOOKBACK_DAY_OPTIONS = [
  { value: 7, label: "近7天" },
  { value: 30, label: "近30天" },
  { value: 90, label: "近90天" },
];

const X_LOOKBACK_DAY_OPTIONS = [
  { value: 1, label: "今天" },
  { value: 7, label: "近7天" },
  { value: 30, label: "近30天" },
];

function uniqueOptions<T extends string>(defaults: readonly T[], dynamicValues: string[]): string[] {
  return Array.from(new Set([...defaults, ...dynamicValues.filter(Boolean)])).sort();
}

export function ProductionPage({ state, setState }: { state: AppState; setState: React.Dispatch<React.SetStateAction<AppState>> }) {
  const [market, setMarket] = useState("");
  const [sources, setSources] = useState<DataSource[]>([]);
  const [topic, setTopic] = useState("");
  const [lookbackDays, setLookbackDays] = useState<number | undefined>(undefined);
  const [provider, setProvider] = useState(DEFAULT_IMAGE_PROVIDER);
  const [fetching, setFetching] = useState(false);
  const [fetchModalOpen, setFetchModalOpen] = useState(false);
  const [loadingRuns, setLoadingRuns] = useState(false);
  const [deletingKey, setDeletingKey] = useState<string | null>(null);
  const [generatingPrompts, setGeneratingPrompts] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [messageApi, messageContextHolder] = message.useMessage();
  const [selectedKeys, setSelectedKeys] = useState<string[]>([]);
  const [activeRecord, setActiveRecord] = useState<HistoricalRecord | null>(null);
  const [drawerTab, setDrawerTab] = useState<DrawerTabKey>("hotspot");
  const [drawerLoading, setDrawerLoading] = useState(false);
  const [generatingElements, setGeneratingElements] = useState(false);
  const [keyword, setKeyword] = useState("");
  const [filters, setFilters] = useState({
    sourcePlatform: "",
    freshness: "",
    adFit: "",
    contentType: "",
    marketTag: "",
    risk: "",
  });
  const [timeRange, setTimeRange] = useState<[string, string] | null>(null);
  const [tablePage, setTablePage] = useState(1);
  const [tablePageSize, setTablePageSize] = useState(10);
  const [tableTotal, setTableTotal] = useState(0);
  const [sortBy, setSortBy] = useState<string>("");
  const [sortOrder, setSortOrder] = useState<"asc" | "desc">("desc");
  const [batchPromptRun, setBatchPromptRun] = useState<{
    run: StoredRun;
    result: GeneratePromptsResult;
    selectedPostIds: string[];
  } | null>(null);

  const current = activeRecord?._run ?? state.runs[0] ?? null;
  const {
    currentPromptRun,
    currentAssetRun,
    selectedPromptIndices,
    savingPrompts,
    singlePromptGenerating,
    singleGenerating,
    syncAssetRun,
    persistRunState,
    persistPromptSelection,
    ensurePromptRun,
    savePromptRun,
    saveCurrentPromptRun,
    generatePromptForActivePost,
    generateAssetsForActivePost,
    updatePromptField,
    updatePromptCnField,
    togglePromptSelection,
    toggleAllPrompts,
  } = useHotspotDrawerController({
    state,
    setState,
    currentRun: current,
    activeRecord,
    provider,
    setNotice,
    setError,
  });

  const runQueryParams = useMemo<FetchHotdataRunsParams>(() => ({
    page: tablePage,
    page_size: tablePageSize,
    source_platform: filters.sourcePlatform || undefined,
    freshness_label: filters.freshness || undefined,
    ad_fit_label: filters.adFit || undefined,
    content_type: filters.contentType || undefined,
    market_tag: filters.marketTag || undefined,
    risk_level: filters.risk || undefined,
    start_time: timeRange?.[0],
    end_time: timeRange?.[1],
    keyword: keyword.trim() || undefined,
    sort_by: sortBy || undefined,
    sort_order: sortBy ? sortOrder : undefined,
  }), [tablePage, tablePageSize, filters, timeRange, keyword, sortBy, sortOrder]);

  const isTikTokOnly = sources.length === 1 && sources[0] === "tiktok";
  const isXOnly = sources.length === 1 && sources[0] === "x";
  const isMultiSource = sources.length > 1;
  const hasTikTok = sources.includes("tiktok");
  const hasGoogle = sources.includes("google");
  const supportsGoogleTrendCategories = !isTikTokOnly && !isMultiSource && sources.some((source) => source === "google");
  const topicSelectDisabled = isMultiSource || isXOnly;
  const lookbackDayOptions = useMemo(() => {
    if (isXOnly) return X_LOOKBACK_DAY_OPTIONS;
    if (isTikTokOnly) return TIKTOK_LOOKBACK_DAY_OPTIONS;
    if (hasTikTok && hasGoogle) return [{ value: 7, label: "近七天" }];
    if (hasGoogle) return GOOGLE_LOOKBACK_DAY_OPTIONS;
    return GENERAL_LOOKBACK_DAY_OPTIONS;
  }, [hasGoogle, hasTikTok, isTikTokOnly, isXOnly]);
  const topicOptions = useMemo<Array<{ value: string; label: string }>>(() => {
    if (isTikTokOnly) {
      return [...TIKTOK_CREATIVE_CENTER_CATEGORIES];
    }
    if (supportsGoogleTrendCategories) {
      return [
        { value: "", label: "所有类别" },
        ...GOOGLE_TRENDS_CATEGORIES,
      ];
    }
    return [
      { value: "", label: "综合热点" },
      { value: "entertainment", label: "娱乐" },
      { value: "sports", label: "体育" },
      { value: "social_news", label: "社会新闻" },
      { value: "holiday", label: "节日" },
      { value: "policy", label: "政策" },
      { value: "consumption", label: "消费" },
      { value: "finance", label: "金融" },
      { value: "technology", label: "科技" },
      { value: "livelihood", label: "民生" },
    ];
  }, [isTikTokOnly, supportsGoogleTrendCategories]);

  useEffect(() => {
    if (topicSelectDisabled) {
      if (topic) {
        setTopic("");
      }
      return;
    }
    if (isTikTokOnly) {
      if (topic && !topic.startsWith(TIKTOK_CREATIVE_CENTER_CATEGORY_PREFIX)) {
        setTopic("");
      }
      return;
    }
    if (supportsGoogleTrendCategories) {
      if (topic && !topic.startsWith(GOOGLE_TRENDS_CATEGORY_PREFIX)) {
        setTopic("");
      }
      return;
    }
    if (topic.startsWith(GOOGLE_TRENDS_CATEGORY_PREFIX) || topic.startsWith(TIKTOK_CREATIVE_CENTER_CATEGORY_PREFIX)) {
      setTopic("");
    }
  }, [topicSelectDisabled, isTikTokOnly, supportsGoogleTrendCategories, topic]);

  useEffect(() => {
    if (lookbackDays && !lookbackDayOptions.some((option) => option.value === lookbackDays)) {
      setLookbackDays(undefined);
    }
  }, [lookbackDayOptions, lookbackDays]);

  useEffect(() => {
    if (!notice) return;
    messageApi.success(notice);
    setNotice(null);
  }, [messageApi, notice]);

  useEffect(() => {
    if (!error) return;
    messageApi.error(error);
    setError(null);
  }, [error, messageApi]);

  useEffect(() => {
    let cancelled = false;
    fetchAppState()
      .then((snapshot) => {
        if (!cancelled) {
          setState((prev) => ({
            ...prev,
            latestPromptRun: snapshot.latestPromptRun,
            latestAssetRun: snapshot.latestAssetRun,
          }));
        }
      })
      .catch(() => {
        // Keep the current in-memory state if the lightweight refresh fails.
      });
    return () => {
      cancelled = true;
    };
  }, [setState]);

  useEffect(() => {
    let cancelled = false;
    setLoadingRuns(true);
    fetchHotdataRuns(runQueryParams)
      .then((pageResult) => {
        if (!cancelled) {
          setState((prev) => ({ ...prev, runs: pageResult.items }));
          setTableTotal(pageResult.total);
        }
      })
      .catch((e: any) => {
        if (!cancelled) {
          setError(e.message ?? "热点列表加载失败");
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoadingRuns(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [runQueryParams, setState]);

  function persistRun(kind: StoredRun["kind"], data: any) {
    const run: StoredRun = {
      id: `${kind}-${data.job_id}`,
      jobId: data.job_id,
      kind,
      createdAt: new Date().toISOString(),
      market,
      outputPath: data.output_path,
      itemCount: data.item_count,
      newsCount: data.news_count,
      socialCount: data.social_count,
      topic: (topic || null) as StoredRun["topic"],
      warnings: data.warnings ?? [],
      selectedPostIds: [],
      activePostId: null,
      records: data.records ?? [],
    };
    return run;
  }

  function mergeRun(jobId: number, updater: (run: StoredRun) => StoredRun) {
    setState((prev) => ({
      ...prev,
      runs: prev.runs.map((run) => (run.jobId === jobId ? updater(run) : run)),
    }));
  }

  function rowKeyOf(record: HistoricalRecord) {
    return `${record._run.jobId}-${record.post_id}`;
  }

  const allRecords = useMemo(
    () => state.runs.flatMap((run) => run.records.map((record) => ({ ...record, _run: run }))),
    [state.runs],
  );
  const allRowKeySet = useMemo(() => new Set(allRecords.map(rowKeyOf)), [allRecords]);

  useEffect(() => {
    setSelectedKeys((keys) => keys.filter((key) => allRowKeySet.has(key)));
  }, [state.runs]);

  useEffect(() => {
    if (!activeRecord) return;
    const nextRun = state.runs.find((run) => run.jobId === activeRecord._run.jobId);
    const nextActive = nextRun?.records.find((record) => record.post_id === activeRecord.post_id) ?? null;
    if (nextRun && nextActive && nextActive !== activeRecord) {
      setActiveRecord({ ...nextActive, _run: nextRun });
    }
  }, [state.runs, activeRecord?.post_id, activeRecord?._run.jobId]);

  useEffect(() => {
    if (!current) return;
    const hasPendingHotspotCn = current.records.some((record) => {
      const status = String(record.hotspot_cn_status || "").trim().toLowerCase();
      return status === "pending" || status === "processing";
    });
    if (!hasPendingHotspotCn) return;
    let cancelled = false;
    const timer = window.setInterval(async () => {
      try {
        const data = await fetchHotdataJob(current.jobId);
        if (cancelled) return;
        mergeRun(current.jobId, (run) => ({
          ...run,
          itemCount: data.item_count,
          newsCount: data.news_count,
          socialCount: data.social_count,
          warnings: data.warnings ?? run.warnings,
          records: data.records ?? run.records,
        }));
      } catch {}
    }, 3000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [current?.jobId, current?.records]);

  useEffect(() => {
    if (!current || !activeRecord) return;
    const needsDetail =
      !activeRecord.hotspot_cn ||
      !activeRecord.ad_material_elements ||
      !activeRecord.ad_material_elements_cn;
    if (!needsDetail) {
      setDrawerLoading(false);
      return;
    }
    let cancelled = false;
    setDrawerLoading(true);
    void fetchHotdataRecordDetail(current.jobId, activeRecord.post_id)
      .then((data) => {
        if (cancelled) return;
        mergeRun(current.jobId, (run) => ({
          ...run,
          warnings: Array.from(new Set([...(run.warnings ?? []), ...(data.warnings ?? [])])),
          records: run.records.map((record) => (
            record.post_id === data.record.post_id ? data.record : record
          )),
        }));
        setActiveRecord({ ...data.record, _run: current });
      })
      .catch((e: any) => {
        if (!cancelled) {
          setError(e.message ?? "热点详情加载失败");
        }
      })
      .finally(() => {
        if (!cancelled) {
          setDrawerLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [current?.jobId, activeRecord?.post_id]);

  async function generateElementsForActiveRecord() {
    if (!current || !activeRecord) return;
    setGeneratingElements(true);
    setError(null);
    setNotice(null);
    try {
      const data = await fetchHotdataRecordDetail(current.jobId, activeRecord.post_id);
      mergeRun(current.jobId, (run) => ({
        ...run,
        warnings: Array.from(new Set([...(run.warnings ?? []), ...(data.warnings ?? [])])),
        records: run.records.map((record) => (
          record.post_id === data.record.post_id ? data.record : record
        )),
      }));
      setActiveRecord({ ...data.record, _run: current });
      setNotice("已生成当前热点的广告要素。");
    } catch (e: any) {
      setError(e.message ?? "广告要素生成失败");
    } finally {
      setGeneratingElements(false);
    }
  }

  const sourcePlatformOptionMap = new Map<string, string>(
    SOURCE_PLATFORM_FILTER_OPTIONS.map((option) => [option.value, option.label]),
  );
  allRecords.forEach((record) => {
    const label = sourcePlatformLabelOf(record, record._run.kind);
    const normalized = label.trim().toLowerCase();
    const matched = SOURCE_PLATFORM_FILTER_OPTIONS.find((option) => option.label.toLowerCase() === normalized);
    sourcePlatformOptionMap.set(matched?.value ?? label, matched?.label ?? label);
  });
  const sourcePlatformOptions = Array.from(sourcePlatformOptionMap.entries()).map(([value, label]) => ({ value, label }));
  const adFitOptions = [...AD_FIT_FILTER_OPTIONS];
  const freshnessOptions = [...FRESHNESS_FILTER_OPTIONS];
  const marketOptions = uniqueOptions(MARKET_TAG_FILTER_OPTIONS, allRecords.map((record) => marketTagOf(record, record._run.market)));
  const contentTypeOptions = [...CONTENT_TYPE_FILTER_OPTIONS];
  const filteredRows = allRecords;
  const selectedRecords = filteredRows.filter((record) => selectedKeys.includes(rowKeyOf(record)));
  const selectedPostIds = selectedRecords.map((record) => String(record.post_id));
  const selectedRunIds = new Set(selectedRecords.map((record) => record._run.jobId));
  const selectedSingleRun = selectedRunIds.size === 1 ? selectedRecords[0]?._run ?? null : null;
  const filteredSelectedCount = selectedRecords.length;
  const drawerStepOrder: DrawerTabKey[] = ["hotspot", "elements", "prompt", "assets"];
  const activeDrawerStepIndex = drawerStepOrder.indexOf(drawerTab);
  const hasNextDrawerStep = activeDrawerStepIndex >= 0 && activeDrawerStepIndex < drawerStepOrder.length - 1;
  const currentPromptPostIds = new Set((currentPromptRun?.prompts ?? []).map((prompt) => String(prompt.post_id || "")).filter(Boolean));
  const latestPromptPostIds = new Set((state.latestPromptRun?.prompts ?? []).map((prompt) => String(prompt.post_id || "")).filter(Boolean));
  const currentSelectionHasPrompts = filteredSelectedCount > 0 && selectedPostIds.every((postId) => currentPromptPostIds.has(String(postId)) || latestPromptPostIds.has(String(postId)));
  const selectedMarket = selectedRecords[0]?._run.market || market || current?.market || "";

  function promptIndicesForPostIds(prompts: Record<string, any>[], postIds: string[]) {
    const selected = new Set(postIds.map(String));
    return prompts
      .map((prompt, index) => selected.has(String(prompt.post_id || "")) ? index : -1)
      .filter((index) => index >= 0);
  }

  function buildRunFromFetchResult(data: any, fallbackMarket: string): StoredRun {
    return {
      id: `selection-${data.job_id}`,
      jobId: data.job_id,
      kind: "combined",
      createdAt: new Date().toISOString(),
      market: fallbackMarket,
      outputPath: data.output_path,
      itemCount: data.item_count,
      newsCount: data.news_count,
      socialCount: data.social_count,
      topic: null,
      warnings: data.warnings ?? [],
      selectedPostIds: selectedPostIds,
      activePostId: activeRecord?.post_id ?? selectedPostIds[0] ?? null,
      records: data.records ?? [],
    };
  }

  async function resolveBatchRunForSelection(): Promise<StoredRun | null> {
    if (!filteredSelectedCount) {
      messageApi.warning("请先选择热点。");
      return null;
    }
    if (selectedSingleRun) return selectedSingleRun;
    const selection = await createHotdataSelection({
      market: selectedMarket || "ph",
      items: selectedRecords.map((record) => ({
        job_id: record._run.jobId,
        post_id: String(record.post_id),
      })),
    });
    return buildRunFromFetchResult(selection, selectedMarket || "ph");
  }

  async function persistSelectedSourceRunStatuses(status: "prompts_generated" | "assets_generated") {
    const grouped = new Map<number, { run: StoredRun; postIds: string[] }>();
    for (const record of selectedRecords) {
      const group = grouped.get(record._run.jobId) ?? { run: record._run, postIds: [] };
      group.postIds.push(String(record.post_id));
      grouped.set(record._run.jobId, group);
    }
    await Promise.all(
      Array.from(grouped.values()).map(({ run, postIds }) =>
        persistRunState(run.id, run.jobId, {
          selectedPostIds: postIds,
          activePostId: activeRecord?.post_id ?? postIds[0] ?? null,
          explicitStatusByPostId: Object.fromEntries(postIds.map((postId) => [postId, status])),
        }),
      ),
    );
  }

  function goToNextDrawerStep() {
    if (!hasNextDrawerStep) return;
    const nextStep = drawerStepOrder[activeDrawerStepIndex + 1];
    if (nextStep) setDrawerTab(nextStep);
  }

  async function fetchSourceRun({ selectDefault = false }: { selectDefault?: boolean } = {}) {
    if (!market) {
      throw new Error("请先选择市场。");
    }
    if (!sources.length) {
      throw new Error("请至少选择一个数据来源。");
    }
    if (!lookbackDays) {
      throw new Error("请选择时间范围。");
    }
    const params: Pick<FetchHotdataParams, "market" | "days" | "topic"> = {
      market,
      days: lookbackDays,
      topic: (topic || null) as FetchHotdataParams["topic"],
    };
    const selectedSources: DataSource[] = sources;
    const data = await fetchHotdata({ ...params, platforms: selectedSources });
    const runKind: StoredRun["kind"] = selectedSources.length > 1 ? "combined" : selectedSources[0] === "tiktok" ? "social" : "ai_public";
    const run = persistRun(runKind, data);
    const defaultSelected = selectDefault
      ? run.records
        .slice(0, 10)
        .map((record) => record.post_id)
      : [];
    setSelectedKeys(defaultSelected.map((postId) => `${run.jobId}-${postId}`));
    setActiveRecord(null);
    await persistRunState(run.id, run.jobId, {
      selectedPostIds: defaultSelected,
      activePostId: null,
    });
    return { run, defaultSelected };
  }

  async function fetchSelectedHotdata(): Promise<boolean> {
    setFetching(true);
    setError(null);
    setNotice(null);
    try {
      const { run } = await fetchSourceRun();
      const nextRunQueryParams = {
        ...runQueryParams,
        page: 1,
        sort_by: undefined,
        sort_order: undefined,
      };
      setTablePage(1);
      setSortBy("");
      setSortOrder("desc");
      const [runsPage, appState] = await Promise.all([fetchHotdataRuns(nextRunQueryParams), fetchAppState()]);
      setState({ ...appState, runs: runsPage.items });
      setTableTotal(runsPage.total);
      setSelectedKeys([]);
      setActiveRecord(null);
      setNotice(`已抓取 ${run.itemCount} 条热点。`);
      return true;
    } catch (e: any) {
      setError(e.message ?? "抓取失败");
      return false;
    } finally {
      setFetching(false);
    }
  }

  async function handleFetchModalConfirm() {
    const success = await fetchSelectedHotdata();
    if (success) {
      setFetchModalOpen(false);
    }
  }

  async function generatePromptsForSelected() {
    if (!selectedPostIds.length) {
      messageApi.warning("请先选择热点。");
      return;
    }
    if (currentSelectionHasPrompts) {
      messageApi.info("当前选中的热点已生成 Prompt，可直接批量生产素材。");
      return;
    }
    setGeneratingPrompts(true);
    setError(null);
    setNotice(null);
    try {
      const batchRun = await resolveBatchRunForSelection();
      if (!batchRun) return;
      await persistRunState(batchRun.id, batchRun.jobId, {
        selectedPostIds,
        activePostId: activeRecord?.post_id ?? selectedPostIds[0] ?? null,
      });
      const promptRun = await ensurePromptRun(batchRun, selectedPostIds);
      setBatchPromptRun({
        run: batchRun,
        result: {
          output_path: promptRun.outputPath,
          prompt_job_id: promptRun.promptJobId,
          prompt_count: promptRun.prompts.length,
          prompts: promptRun.prompts,
        },
        selectedPostIds: [...selectedPostIds],
      });
      await persistSelectedSourceRunStatuses("prompts_generated");
      setDrawerTab("prompt");
      setNotice(`已为 ${selectedPostIds.length} 条热点生成 Prompt。`);
    } catch (e: any) {
      setError(e.message ?? "批量生成 Prompt 失败");
    } finally {
      setGeneratingPrompts(false);
    }
  }

  async function generateForSelected() {
    if (!selectedPostIds.length) {
      messageApi.warning("请先选择热点。");
      return;
    }
    const usablePromptRun =
      batchPromptRun &&
      batchPromptRun.selectedPostIds.length === selectedPostIds.length &&
      batchPromptRun.selectedPostIds.every((postId) => selectedPostIds.includes(postId))
        ? batchPromptRun.result
        : state.latestPromptRun && selectedPostIds.every((postId) => latestPromptPostIds.has(postId))
          ? {
              output_path: state.latestPromptRun.outputPath,
              prompt_job_id: state.latestPromptRun.jobId,
              prompt_count: state.latestPromptRun.prompts.length,
              prompts: state.latestPromptRun.prompts,
            }
          : null;
    if (!usablePromptRun) {
      messageApi.warning("请先为当前选中的热点批量生成 Prompt。");
      return;
    }
    setGenerating(true);
    setError(null);
    setNotice(null);
    try {
      const batchRun = batchPromptRun?.result.prompt_job_id === usablePromptRun.prompt_job_id
        ? batchPromptRun.run
        : await resolveBatchRunForSelection();
      if (!batchRun) return;
      await persistRunState(batchRun.id, batchRun.jobId, {
        selectedPostIds,
        activePostId: activeRecord?.post_id ?? selectedPostIds[0] ?? null,
      });
      await savePromptRun(usablePromptRun.prompt_job_id, usablePromptRun.prompts);
      const nextSelectedPromptIndices = promptIndicesForPostIds(usablePromptRun.prompts, selectedPostIds);
      if (!nextSelectedPromptIndices.length) {
        throw new Error("当前没有选中的提示词可用于批量生图。");
      }
      const assetResult = await generateAssets({
        prompts_json_path: usablePromptRun.output_path,
        provider,
        prompt_indices: nextSelectedPromptIndices,
      });
      const assetRun = await cacheAssetRun(assetResult, usablePromptRun.output_path);
      syncAssetRun(assetRun);
      await persistRunState(batchRun.id, batchRun.jobId, {
        selectedPostIds,
        activePostId: activeRecord?.post_id ?? null,
        explicitStatusByPostId: Object.fromEntries(selectedPostIds.map((postId) => [postId, "assets_generated"])),
      });
      await persistSelectedSourceRunStatuses("assets_generated");
      setDrawerTab("assets");
      setNotice(`批量生产完成，已生成 ${assetResult.generated_files.length} 张素材。`);
    } catch (e: any) {
      setError(imageGenerationErrorMessage(e.message ?? "批量生产失败"));
    } finally {
      setGenerating(false);
    }
  }

  async function deleteRecord(record: HistoricalRecord) {
    const key = rowKeyOf(record);
    Modal.confirm({
      title: "确认删除热点",
      content: "将删除该热点以及关联 Prompt、素材记录和本地缓存。此操作不可恢复。",
      okText: "确认删除",
      okButtonProps: { danger: true },
      cancelText: "取消",
      centered: true,
      async onOk() {
        setDeletingKey(key);
        setError(null);
        setNotice(null);
        try {
          const result = await deleteHotdataRecords(record._run.jobId, [String(record.post_id)]);
          const deleted = new Set((result.deletedPostIds ?? []).map(String));
          const cachedAssetTouched = (state.latestAssetRun?.assets ?? []).some((asset) =>
            deleted.has(String((asset as Record<string, unknown>).post_id || "")),
          );
          if (cachedAssetTouched) {
            await clearPersistedAssetRun();
          }
          const [runsPage, appState] = await Promise.all([fetchHotdataRuns(runQueryParams), fetchAppState()]);
          setState({ ...appState, runs: runsPage.items, latestAssetRun: cachedAssetTouched ? null : appState.latestAssetRun });
          setTableTotal(runsPage.total);
          setSelectedKeys((keys) => keys.filter((item) => item !== key));
          if (activeRecord && rowKeyOf(activeRecord) === key) {
            setActiveRecord(null);
          }
          setNotice(`已删除 ${result.deletedCount} 条热点记录。`);
        } catch (e: any) {
          setError(e.message ?? "删除失败");
          throw e;
        } finally {
          setDeletingKey(null);
        }
      },
    });
  }

  const columns: ColumnsType<HistoricalRecord> = [
    {
      title: "标题",
      dataIndex: "post_id",
      width: 400,
      fixed: "left",
      render: (_, record) => {
        const translating = isHotspotTranslationLoading(record);
        return (
          <button className="table-link" onClick={() => {
            setActiveRecord(record);
            setDrawerTab("hotspot");
          }}>
            <span className="bold clamp2">{textValue(cardTitle(record))}</span>
            {translating ? (
              <span className="inline-loading small" role="status" aria-live="polite">
                <Loader2 className="spin" size={13} />
                内容补全中…
              </span>
            ) : (
              <span className="muted small clamp2">{recordHotspotCn(record).summary || record.source_content || record.post_id}</span>
            )}
          </button>
        );
      },
    },
    {
      title: "来源平台",
      width: 105,
      render: (_, record) => (
        <Space direction="vertical" size={2}>
          <Tag>{sourcePlatformLabelOf(record, record._run.kind)}</Tag>
          {Boolean(sourceSiteNameOf(record)) && <Typography.Text type="secondary" className="small clamp2">{sourceSiteNameOf(record)}</Typography.Text>}
        </Space>
      ),
    },
    {
      title: "google搜索量级",
      key: "search_volume",
      width: 180,
      sorter: true,
      sortOrder: sortBy === "search_volume" ? (sortOrder === "asc" ? "ascend" : "descend") : null,
      render: (_, record) => (
        <Typography.Text>{isGoogleTrendRecord(record) ? googleApproxTrafficOf(record) || "暂无" : ""}</Typography.Text>
      ),
    },
    {
      title: "相关讨论量",
      width: 160,
      sorter: (a, b) => xTweetCountValueOf(a) - xTweetCountValueOf(b),
      render: (_, record) => (
        <Typography.Text>{isXTrendRecord(record) ? xTweetCountLabelOf(record) || "暂无" : ""}</Typography.Text>
      ),
    },
    {
      title: "TikTok数据",
      width: 150,
      render: (_, record) => {
        const metrics = tiktokPostsViewsOf(record);
        if (record.source_platform !== "tiktok" || (!metrics.posts && !metrics.views)) {
          return "";
        }
        return (
          <Space direction="vertical" size={0}>
            <Typography.Text>{metrics.views || "暂无"} 播放</Typography.Text>
            <Typography.Text type="secondary" className="small">{metrics.posts || "暂无"} 帖子</Typography.Text>
          </Space>
        );
      },
    },
    {
      title: "广告适配分",
      width: 110,
      render: (_, record) => {
        const label = adFitLabelOf(record);
        const color = label === "推荐" ? "green" : label === "谨慎" ? "gold" : "red";
        return <Tooltip title={adFitReasonOf(record)}><Tag color={color}>{label}</Tag></Tooltip>;
      },
    },
    {
      title: "时效性标签",
      width: 108,
      render: (_, record) => {
        const label = freshnessLabelOf(record);
        const color = label === "爆发中" ? "volcano" : label === "上升中" ? "blue" : "default";
        return <Tooltip title={freshnessReasonOf(record)}><Tag color={color}>{label}</Tag></Tooltip>;
      },
    },
    {
      title: "市场标签",
      width: 92,
      render: (_, record) => <Tag color="geekblue">{marketTagOf(record, record._run.market)}</Tag>,
    },
    {
      title: "内容类型",
      width: 112,
      render: (_, record) => <Tag color="purple">{contentTypeOf(record)}</Tag>,
    },
    {
      title: "风险标签",
      width: 100,
      render: (_, record) => {
        const risk = riskLevelOf(record);
        const color = risk === "high" ? "red" : risk === "medium" ? "gold" : "green";
        return <Tooltip title={riskReasonOf(record)}><Tag color={color}>{RISK_LABELS[risk]}</Tag></Tooltip>;
      },
    },
    {
      title: "热点时间",
      key: "hotspot_time",
      width: 160,
      sorter: true,
      sortOrder: sortBy === "hotspot_time" ? (sortOrder === "asc" ? "ascend" : "descend") : null,
      render: (_, record) => <Typography.Text type="secondary">{formatDate(hotspotTimeOf(record) || record._run.createdAt)}</Typography.Text>,
    },
    {
      title: "拉取时间",
      width: 160,
      render: (_, record) => <Typography.Text type="secondary">{formatDate(record._run.createdAt)}</Typography.Text>,
    },
    {
      title: "操作",
      width: 136,
      fixed: "right",
      render: (_, record) => (
        <Space size={6} onClick={(event) => event.stopPropagation()}>
          <AntButton
            size="small"
            icon={<Play size={13} />}
            onClick={() => {
              setActiveRecord(record);
              setDrawerTab("hotspot");
              void persistRunState(record._run.id, record._run.jobId, { activePostId: record.post_id });
            }}
          >
            生产
          </AntButton>
          <AntButton
            size="small"
            danger
            icon={deletingKey === rowKeyOf(record) ? <Loader2 className="spin" size={13} /> : <Trash2 size={13} />}
            loading={deletingKey === rowKeyOf(record)}
            onClick={() => {
              void deleteRecord(record);
            }}
          />
        </Space>
      ),
    },
  ];

  return (
    <div className="page production-page">
      {messageContextHolder}
      <header className="page-header">
        <div>
          <h1>生产</h1>
          <p>抓取热点后自动生成广告要素与 Prompt，素材在抽屉中按热点逐条查看和生成</p>
        </div>
      </header>

      <section className="card production-config">
        <div className="card-title">
          <TrendingUp size={16} />
          热点筛选
        </div>
        <div className="production-form-grid filter-grid">
          <AntInput.Search placeholder="搜索标题或内容" value={keyword} onChange={(e) => { setKeyword(e.target.value); setTablePage(1); }} allowClear />
          <RangePicker
            showTime
            placeholder={["开始时间", "结束时间"]}
            onChange={(_, values) => {
              setTimeRange(values[0] && values[1] ? [values[0], values[1]] : null);
              setTablePage(1);
            }}
          />
          <Select allowClear placeholder="来源平台" value={filters.sourcePlatform || undefined} onChange={(value) => { setFilters((prev) => ({ ...prev, sourcePlatform: value || "" })); setTablePage(1); }} options={sourcePlatformOptions} />
          <Select allowClear placeholder="时效标签" value={filters.freshness || undefined} onChange={(value) => { setFilters((prev) => ({ ...prev, freshness: value || "" })); setTablePage(1); }} options={freshnessOptions.map((value) => ({ value, label: value }))} />
          <Select allowClear placeholder="广告适配分" value={filters.adFit || undefined} onChange={(value) => { setFilters((prev) => ({ ...prev, adFit: value || "" })); setTablePage(1); }} options={adFitOptions.map((value) => ({ value, label: value }))} />
          <Select allowClear placeholder="内容类型" value={filters.contentType || undefined} onChange={(value) => { setFilters((prev) => ({ ...prev, contentType: value || "" })); setTablePage(1); }} options={contentTypeOptions.map((value) => ({ value, label: value }))} />
          <Select allowClear placeholder="市场标签" value={filters.marketTag || undefined} onChange={(value) => { setFilters((prev) => ({ ...prev, marketTag: value || "" })); setTablePage(1); }} options={marketOptions.map((value) => ({ value, label: value }))} />
          <Select allowClear placeholder="风险标签" value={filters.risk || undefined} onChange={(value) => { setFilters((prev) => ({ ...prev, risk: value || "" })); setTablePage(1); }} options={Object.entries(RISK_LABELS).map(([value, label]) => ({ value, label }))} />
        </div>
        <Space wrap className="filter-actions">
          <AntButton type="primary" icon={fetching ? <Loader2 className="spin" size={14} /> : <TrendingUp size={14} />} onClick={() => setFetchModalOpen(true)} loading={fetching}>
            拉取热点
          </AntButton>
          <AntButton icon={generatingPrompts ? <Loader2 className="spin" size={14} /> : <FileText size={14} />} disabled={generatingPrompts} onClick={generatePromptsForSelected} loading={generatingPrompts}>
            批量生成 Prompt
          </AntButton>
          <Space.Compact>
            <Select
              value={provider}
              onChange={setProvider}
              options={IMAGE_PROVIDER_OPTIONS}
              style={{ width: 220 }}
              aria-label="生成模型"
            />
            <AntButton type="primary" ghost icon={generating ? <Loader2 className="spin" size={14} /> : <Image size={14} />} disabled={generating} onClick={generateForSelected} loading={generating}>
              批量生产素材
            </AntButton>
          </Space.Compact>
          <Typography.Text type="secondary">已选 {filteredSelectedCount} 条</Typography.Text>
        </Space>
      </section>

      <Modal
        title="拉取热点"
        open={fetchModalOpen}
        onCancel={() => setFetchModalOpen(false)}
        onOk={handleFetchModalConfirm}
        confirmLoading={fetching}
        okText="开始拉取"
        cancelText="取消"
        width={820}
        destroyOnHidden
      >
        <Form layout="vertical">
          <div className="fetch-modal-grid">
            <Form.Item label="市场">
              <Select
                allowClear
                placeholder="选择市场"
                value={market || undefined}
                onChange={setMarket}
                options={MARKET_OPTIONS}
              />
            </Form.Item>
            <Form.Item label="数据来源">
              <Select
                mode="multiple"
                showSearch={false}
                placeholder="选择数据来源"
                value={sources}
                onChange={(value) => setSources(value)}
                options={DATA_SOURCE_OPTIONS}
              />
            </Form.Item>
            <Form.Item label="主题">
              <Select
                allowClear
                disabled={topicSelectDisabled}
                showSearch={!topicSelectDisabled && (supportsGoogleTrendCategories || isTikTokOnly)}
                optionFilterProp="label"
                placeholder={isXOnly ? "X 暂不支持主题选择" : isMultiSource ? "多来源拉取不选择主题" : "选择主题"}
                value={topic || undefined}
                onChange={(value) => setTopic(value || "")}
                options={topicOptions}
              />
            </Form.Item>
            <Form.Item label="时间范围">
              <Select
                allowClear
                placeholder="选择时间范围"
                value={lookbackDays}
                onChange={setLookbackDays}
                options={lookbackDayOptions}
              />
            </Form.Item>
          </div>
        </Form>
      </Modal>

      <section className="card production-table-card">
        <div className="row-between" style={{ marginBottom: 14 }}>
          <div className="card-title" style={{ marginBottom: 0 }}>
            <TrendingUp size={16} />
            热点列表
          </div>
        </div>
        <Table
          rowKey={rowKeyOf}
          size="middle"
          loading={fetching || loadingRuns}
          dataSource={filteredRows}
          columns={columns}
          scroll={{ x: 1640 }}
          pagination={{
            current: tablePage,
            pageSize: tablePageSize,
            total: tableTotal,
            showQuickJumper: true,
            showSizeChanger: true,
            showTotal: (total) => `共 ${total} 条`,
          }}
          onChange={(pagination, _, sorter) => {
            setTablePage(pagination.current || 1);
            setTablePageSize(pagination.pageSize || tablePageSize);
            const activeSorter = Array.isArray(sorter) ? sorter[0] : sorter;
            const columnKey = String(activeSorter?.columnKey || "");
            if ((columnKey === "search_volume" || columnKey === "hotspot_time") && activeSorter?.order) {
              setSortBy(columnKey);
              setSortOrder(activeSorter.order === "ascend" ? "asc" : "desc");
              setTablePage(1);
            } else if (sortBy) {
              setSortBy("");
              setSortOrder("desc");
              setTablePage(1);
            }
          }}
          locale={{ emptyText: <Empty description="暂无热点记录" /> }}
          rowSelection={{
            selectedRowKeys: selectedKeys,
            onChange: (keys) => {
              const nextSelectedKeys = keys.map(String);
              setSelectedKeys(nextSelectedKeys);
              const grouped = new Map<number, { run: StoredRun; postIds: string[] }>();
              for (const record of filteredRows) {
                if (!nextSelectedKeys.includes(rowKeyOf(record))) continue;
                const group = grouped.get(record._run.jobId) ?? { run: record._run, postIds: [] };
                group.postIds.push(String(record.post_id));
                grouped.set(record._run.jobId, group);
              }
              for (const { run, postIds } of grouped.values()) {
                void persistRunState(run.id, run.jobId, { selectedPostIds: postIds, activePostId: activeRecord?.post_id ?? null });
              }
            },
          }}
          onRow={(record) => ({
            onClick: () => {
              setActiveRecord(record);
              setDrawerTab("hotspot");
              void persistRunState(record._run.id, record._run.jobId, { activePostId: record.post_id });
            },
          })}
        />
      </section>

      <HotspotDetailDrawer
        activeRecord={activeRecord}
        currentRun={current}
        currentPromptRun={currentPromptRun}
        currentAssetRun={currentAssetRun}
        drawerTab={drawerTab}
        setDrawerTab={setDrawerTab}
        open={!!activeRecord}
        onClose={() => setActiveRecord(null)}
        loading={drawerLoading}
        editablePrompt
        elementsGenerating={generatingElements}
        savingPrompts={savingPrompts}
        singlePromptGenerating={singlePromptGenerating}
        singleGenerating={singleGenerating}
        generatingPrompts={generatingPrompts}
        onGenerateElements={() => {
          void generateElementsForActiveRecord();
        }}
        onSavePrompts={() => {
          void saveCurrentPromptRun();
        }}
        onGeneratePrompts={() => {
          void generatePromptForActivePost().then(() => setDrawerTab("prompt"));
        }}
        onGenerateAssets={() => {
          void generateAssetsForActivePost().then(() => setDrawerTab("assets")).catch(() => {});
        }}
        provider={provider}
        onProviderChange={setProvider}
        onUpdatePromptField={updatePromptField}
        onUpdatePromptCnField={updatePromptCnField}
        selectedPromptIndices={selectedPromptIndices}
        onTogglePromptSelection={togglePromptSelection}
        onToggleAllPrompts={toggleAllPrompts}
        canGoNext={hasNextDrawerStep}
        onGoNext={goToNextDrawerStep}
        nextLabel="下一步"
      />
    </div>
  );
}
