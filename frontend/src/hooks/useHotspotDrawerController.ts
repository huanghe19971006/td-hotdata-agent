import { useMemo, useState } from "react";
import {
  generateAssets,
  generatePrompts,
  savePrompts,
  updateHotdataRunState,
  updatePromptRunState,
  type GeneratePromptsResult,
  type HotdataRecord,
} from "../apis/api";
import { recordAdElements } from "../utils/hotdata";
import type { AppState, StoredRun } from "../types/index";
import { cacheAssetRun } from "../utils/browserAssetCache";
import { DEFAULT_IMAGE_PROVIDER, imageGenerationErrorMessage } from "../constants/imageProviders";

type ControllerParams = {
  state: AppState;
  setState: React.Dispatch<React.SetStateAction<AppState>>;
  currentRun: StoredRun | null;
  activeRecord: HotdataRecord | null;
  provider?: string;
  setNotice?: React.Dispatch<React.SetStateAction<string | null>>;
  setError?: React.Dispatch<React.SetStateAction<string | null>>;
};

export function useHotspotDrawerController({
  state,
  setState,
  currentRun,
  activeRecord,
  provider = DEFAULT_IMAGE_PROVIDER,
  setNotice,
  setError,
}: ControllerParams) {
  const [savingPrompts, setSavingPrompts] = useState(false);
  const [singlePromptGenerating, setSinglePromptGenerating] = useState(false);
  const [singleGenerating, setSingleGenerating] = useState(false);

  const currentPromptRun = currentRun && state.latestPromptRun?.inputRef === currentRun.outputPath
    ? state.latestPromptRun
    : null;
  const currentAssetRun = currentPromptRun && state.latestAssetRun?.promptsRef === currentPromptRun.outputPath
    ? state.latestAssetRun
    : null;
  const selectedPromptIndices = currentPromptRun?.selectedPromptIndices ?? [];

  function promptRunCoversPostIds(prompts: Record<string, any>[], postIds: string[]) {
    const required = new Set(postIds.map(String));
    const covered = new Set(
      prompts
        .map((prompt) => String(prompt.post_id || ""))
        .filter(Boolean),
    );
    if (!required.size) return false;
    for (const postId of required) {
      if (!covered.has(postId)) return false;
    }
    return true;
  }

  function syncPromptRun(result: GeneratePromptsResult, run: StoredRun, nextSelectedPromptIndices: number[]) {
    setState((prev) => ({
      ...prev,
      latestPromptRun: {
        jobId: result.prompt_job_id,
        createdAt: new Date().toISOString(),
        market: run.market,
        inputRef: run.outputPath,
        outputPath: result.output_path,
        prompts: result.prompts,
        selectedPromptIndices: nextSelectedPromptIndices,
      },
    }));
  }

  function syncAssetRun(assetRun: AppState["latestAssetRun"]) {
    setState((prev) => ({
      ...prev,
      latestAssetRun: assetRun,
    }));
  }

  function promptIndicesForPostIds(prompts: Record<string, any>[], postIds: string[]) {
    const selected = new Set(postIds.map(String));
    return prompts
      .map((prompt, index) => selected.has(String(prompt.post_id || "")) ? index : -1)
      .filter((index) => index >= 0);
  }

  function defaultPromptSelection(prompts: Record<string, any>[], postIds: string[]) {
    const matchingPromptIndices = promptIndicesForPostIds(prompts, postIds);
    if (matchingPromptIndices.length) {
      return [matchingPromptIndices[0]];
    }
    return prompts.length ? [0] : [];
  }

  async function persistRunState(runId: string, jobId: number, payload: {
    selectedPostIds?: string[];
    activePostId?: string | null;
    explicitStatusByPostId?: Record<string, string>;
  }) {
    setState((prev) => ({
      ...prev,
      runs: prev.runs.map((run) => {
        if (run.id !== runId) return run;
        const selectedSet = new Set(payload.selectedPostIds ?? run.selectedPostIds ?? []);
        return {
          ...run,
          selectedPostIds: payload.selectedPostIds ?? run.selectedPostIds ?? [],
          activePostId: payload.activePostId === undefined ? run.activePostId : payload.activePostId,
          records: run.records.map((record) => {
            const postId = String(record.post_id || "");
            if (payload.explicitStatusByPostId?.[postId]) {
              return { ...record, production_status: payload.explicitStatusByPostId[postId] };
            }
            if (payload.selectedPostIds) {
              const currentStatus = String(record.production_status || "").trim();
              if (selectedSet.has(postId) && ["", "pending", "elements_generated", "selected"].includes(currentStatus)) {
                return { ...record, production_status: "selected" };
              }
              if (!selectedSet.has(postId) && currentStatus === "selected") {
                return { ...record, production_status: Object.keys(recordAdElements(record)).length ? "elements_generated" : "pending" };
              }
            }
            return record;
          }),
        };
      }),
    }));
    try {
      await updateHotdataRunState(jobId, payload);
    } catch (e) {
      console.error("Failed to persist hotdata run state", e);
    }
  }

  async function persistPromptSelection(promptJobId: number, nextSelectedPromptIndices: number[]) {
    setState((prev) => prev.latestPromptRun ? ({
      ...prev,
      latestPromptRun: {
        ...prev.latestPromptRun,
        selectedPromptIndices: nextSelectedPromptIndices,
      },
    }) : prev);
    try {
      await updatePromptRunState(promptJobId, { selectedPromptIndices: nextSelectedPromptIndices });
    } catch (e) {
      console.error("Failed to persist prompt selection", e);
    }
  }

  const activePromptEntries = useMemo(() => {
    if (!activeRecord || !currentPromptRun) return [];
    return currentPromptRun.prompts
      .map((prompt, index) => ({ prompt, index }))
      .filter(({ prompt }) => String(prompt.post_id || "") === String(activeRecord.post_id || ""));
  }, [activeRecord, currentPromptRun]);

  async function ensurePromptRun(run: StoredRun, postIds: string[]) {
    if (
      state.latestPromptRun?.inputRef === run.outputPath &&
      state.latestPromptRun.prompts.length > 0 &&
      promptRunCoversPostIds(state.latestPromptRun.prompts, postIds)
    ) {
      const fallbackPromptIndices = defaultPromptSelection(state.latestPromptRun.prompts, postIds);
      const preservedPromptIndices = state.latestPromptRun.selectedPromptIndices?.length
        ? state.latestPromptRun.selectedPromptIndices
        : fallbackPromptIndices;
      syncPromptRun(
        {
          output_path: state.latestPromptRun.outputPath,
          prompt_job_id: state.latestPromptRun.jobId,
          prompt_count: state.latestPromptRun.prompts.length,
          prompts: state.latestPromptRun.prompts,
        },
        run,
        preservedPromptIndices,
      );
      return {
        outputPath: state.latestPromptRun.outputPath,
        promptJobId: state.latestPromptRun.jobId,
        prompts: state.latestPromptRun.prompts,
        selectedPromptIndices: preservedPromptIndices,
      };
    }

    const promptResult = await generatePrompts({
      market: run.market,
      asset_type: "image",
      input_path: run.outputPath,
      selected_post_ids: postIds,
    });
    const nextSelectedPromptIndices = defaultPromptSelection(promptResult.prompts, postIds);
    syncPromptRun(promptResult, run, nextSelectedPromptIndices);
    await updatePromptRunState(promptResult.prompt_job_id, { selectedPromptIndices: nextSelectedPromptIndices });
    await persistRunState(run.id, run.jobId, {
      selectedPostIds: postIds,
      activePostId: activeRecord?.post_id ?? postIds[0] ?? null,
      explicitStatusByPostId: Object.fromEntries(postIds.map((postId) => [postId, "prompts_generated"])),
    });
    return {
      outputPath: promptResult.output_path,
      promptJobId: promptResult.prompt_job_id,
      prompts: promptResult.prompts,
      selectedPromptIndices: nextSelectedPromptIndices,
    };
  }

  async function savePromptRun(promptJobId: number, prompts: Record<string, any>[]) {
    setSavingPrompts(true);
    try {
      const result = await savePrompts({ prompt_job_id: promptJobId, prompts });
      setState((prev) => prev.latestPromptRun ? ({
        ...prev,
        latestPromptRun: {
          ...prev.latestPromptRun,
          outputPath: result.output_path,
          prompts: result.prompts,
        },
      }) : prev);
      return result;
    } finally {
      setSavingPrompts(false);
    }
  }

  async function saveCurrentPromptRun() {
    if (!currentPromptRun) {
      throw new Error("当前没有可保存的 Prompt。");
    }
    return savePromptRun(currentPromptRun.jobId, currentPromptRun.prompts);
  }

  async function generatePromptForActivePost() {
    if (!currentRun || !activeRecord) return;
    setSinglePromptGenerating(true);
    try {
      setError?.(null);
      setNotice?.(null);
      const activePostId = String(activeRecord.post_id || "");
      const hasExistingPrompt = !!currentPromptRun?.prompts.some((prompt) => String(prompt.post_id || "") === activePostId);
      if (hasExistingPrompt) {
        throw new Error("当前热点已有 Prompt，无需重复生成。");
      }
      await ensurePromptRun(currentRun, [activePostId]);
      setNotice?.("已为当前热点生成 Prompt。");
    } finally {
      setSinglePromptGenerating(false);
    }
  }

  async function generateAssetsForActivePost() {
    if (!currentRun || !activeRecord) return;
    if (!currentPromptRun) {
      throw new Error("请先生成 Prompt。");
    }
    setSingleGenerating(true);
    setError?.(null);
    setNotice?.(null);
    try {
      await savePromptRun(currentPromptRun.jobId, currentPromptRun.prompts);
      const nextSelectedPromptIndices = (currentPromptRun.selectedPromptIndices ?? [])
        .filter((index) => String(currentPromptRun.prompts[index]?.post_id || "") === String(activeRecord.post_id || ""));
      if (!nextSelectedPromptIndices.length) {
        throw new Error("请先在 Prompt 步骤勾选要生图的提示词。");
      }
      const assetResult = await generateAssets({
        prompts_json_path: currentPromptRun.outputPath,
        provider,
        prompt_indices: nextSelectedPromptIndices,
      });
      const assetRun = await cacheAssetRun(assetResult, currentPromptRun.outputPath);
      syncAssetRun(assetRun);
      await persistRunState(currentRun.id, currentRun.jobId, {
        selectedPostIds: [activeRecord.post_id],
        activePostId: activeRecord.post_id,
        explicitStatusByPostId: { [activeRecord.post_id]: "assets_generated" },
      });
      setNotice?.(`已为当前热点生成 ${assetResult.generated_files.length} 张素材。`);
    } catch (e: any) {
      setError?.(imageGenerationErrorMessage(e.message ?? "生成素材失败"));
      throw e;
    } finally {
      setSingleGenerating(false);
    }
  }

  function updatePromptField(index: number, field: string, value: string) {
    setState((prev) => {
      if (!prev.latestPromptRun) return prev;
      const prompts = [...prev.latestPromptRun.prompts];
      prompts[index] = { ...prompts[index], [field]: value };
      return { ...prev, latestPromptRun: { ...prev.latestPromptRun, prompts } };
    });
  }

  function updatePromptCnField(index: number, field: string, value: string) {
    setState((prev) => {
      if (!prev.latestPromptRun) return prev;
      const prompts = [...prev.latestPromptRun.prompts];
      prompts[index] = {
        ...prompts[index],
        prompt_cn: {
          ...(prompts[index].prompt_cn ?? {}),
          [field]: value,
        },
      };
      return { ...prev, latestPromptRun: { ...prev.latestPromptRun, prompts } };
    });
  }

  function togglePromptSelection(index: number) {
    if (!currentPromptRun) return;
    const next = new Set(currentPromptRun.selectedPromptIndices ?? []);
    if (next.has(index)) next.delete(index); else next.add(index);
    void persistPromptSelection(currentPromptRun.jobId, Array.from(next).sort((a, b) => a - b));
  }

  function toggleAllPrompts() {
    if (!currentPromptRun) return;
    const next = currentPromptRun.selectedPromptIndices.length === currentPromptRun.prompts.length
      ? []
      : currentPromptRun.prompts.map((_, index) => index);
    void persistPromptSelection(currentPromptRun.jobId, next);
  }

  return {
    currentPromptRun,
    currentAssetRun,
    selectedPromptIndices,
    savingPrompts,
    singlePromptGenerating,
    singleGenerating,
    syncAssetRun,
    activePromptEntries,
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
  };
}
