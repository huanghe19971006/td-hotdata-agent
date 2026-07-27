import { useState } from "react";
import { AlertCircle, CheckCircle2, Download, FileText, Image, Loader2, Sparkles, X, ZoomIn } from "lucide-react";
import { generateAssets, updatePromptRunState } from "../apis/api";
import { useResolvedAssetUrls } from "../hooks/useResolvedAssetUrls";
import type { AppState } from "../types/index";
import { cacheAssetRun } from "../utils/browserAssetCache";
import { DEFAULT_IMAGE_PROVIDER, IMAGE_PROVIDER_OPTIONS, imageGenerationErrorMessage } from "../constants/imageProviders";
import { dimColor, formatDate, promptLabel, promptTextOf } from "../utils/hotdata";

export function GalleryPage({ state, setState }: { state: AppState; setState: React.Dispatch<React.SetStateAction<AppState>> }) {
  const promptRun = state.latestPromptRun;
  const [provider, setProvider] = useState(DEFAULT_IMAGE_PROVIDER);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [lightboxSrc, setLightboxSrc] = useState<string | null>(null);
  const selectedPromptIndices = promptRun?.selectedPromptIndices ?? [];

  function togglePromptIndex(index: number) {
    setState((prev) => {
      if (!prev.latestPromptRun) return prev;
      const current = new Set(prev.latestPromptRun.selectedPromptIndices);
      if (current.has(index)) current.delete(index); else current.add(index);
      const nextSelectedPromptIndices = Array.from(current);
      void updatePromptRunState(prev.latestPromptRun.jobId, { selectedPromptIndices: nextSelectedPromptIndices }).catch((e) => {
        console.error("Failed to persist prompt selection", e);
      });
      return { ...prev, latestPromptRun: { ...prev.latestPromptRun, selectedPromptIndices: nextSelectedPromptIndices } };
    });
  }

  async function onGenerateAssets() {
    if (!promptRun) return;
    setLoading(true); setError(null);
    try {
      const result = await generateAssets({
        prompts_json_path: promptRun.outputPath,
        provider,
        prompt_indices: selectedPromptIndices.length ? selectedPromptIndices : undefined,
      });
      const assetRun = await cacheAssetRun(result, promptRun.outputPath);
      setState((prev) => ({
        ...prev,
        latestAssetRun: assetRun,
      }));
    } catch (e: any) {
      const message = imageGenerationErrorMessage(e.message);
      setError(message);
      setState((prev) => ({
        ...prev,
        latestAssetRun: {
          jobId: 0,
          createdAt: new Date().toISOString(),
          provider, promptsRef: null, outputDir: "", files: [], assets: [],
          errorMessage: message,
        },
      }));
    } finally {
      setLoading(false);
    }
  }

  const assetRun = state.latestAssetRun;
  const prompts = promptRun?.prompts ?? [];
  const assetSrcMap = useResolvedAssetUrls(assetRun?.files ?? []);

  function downloadAsset(src: string, name: string) {
    const link = document.createElement("a");
    link.href = src;
    link.download = name || "asset.png";
    document.body.appendChild(link);
    link.click();
    link.remove();
  }

  return (
    <div className="page">
      <header className="page-header">
        <div>
          <h1>素材</h1>
          <p>查看生成结果，必要时选择 Prompt 重新生成图片</p>
        </div>
      </header>

      {/* Prompt selector */}
      {prompts.length > 0 && (
        <section className="card">
          <div className="row-between" style={{ marginBottom: 14 }}>
            <div className="card-title" style={{ marginBottom: 0 }}>
              <div className="card-title-icon" style={{ background: "#ede9fe", color: "#5b21b6" }}>
                <FileText size={15} />
              </div>
              选择要生成的 Prompt
            </div>
            <div className="row">
              <span className="muted small">{selectedPromptIndices.length > 0 ? `已选 ${selectedPromptIndices.length} 条` : "不选则全部生成"}</span>
              {selectedPromptIndices.length > 0 && (
                <button
                  className="ghost sm"
                  onClick={() => setState((prev) => {
                    if (prev.latestPromptRun) {
                      void updatePromptRunState(prev.latestPromptRun.jobId, { selectedPromptIndices: [] }).catch((e) => {
                        console.error("Failed to clear prompt selection", e);
                      });
                    }
                    return { ...prev, latestPromptRun: prev.latestPromptRun ? { ...prev.latestPromptRun, selectedPromptIndices: [] } : null };
                  })}
                >
                  清空选择
                </button>
              )}
            </div>
          </div>
          <div className="prompt-select-grid">
            {prompts.map((prompt, index) => {
              const dim = prompt.image_prompt_dimension_id || "general";
              const dc = dimColor(dim);
              const text = promptTextOf(prompt);
              const selected = selectedPromptIndices.includes(index);
              return (
                <label key={index} className={`prompt-select-card${selected ? " selected" : ""}`}>
                  <input type="checkbox" checked={selected} onChange={() => togglePromptIndex(index)} />
                  <div>
                    <div className="row" style={{ gap: 6, marginBottom: 4 }}>
                      <span style={{ fontWeight: 700, fontSize: 12.5, color: "var(--text)" }}>{promptLabel(prompt, index)}</span>
                      <span style={{ background: dc.bg, color: dc.color, padding: "1px 7px", borderRadius: 12, fontSize: 11, fontWeight: 700 }}>{dim}</span>
                    </div>
                    <div className="prompt-select-text">{text}</div>
                  </div>
                </label>
              );
            })}
          </div>
        </section>
      )}

      {error && (
        <div className="alert error">
          <AlertCircle size={16} className="alert-icon" />
          <div className="alert-body"><div className="alert-title">生成失败</div><div>{error}</div></div>
        </div>
      )}

      <section className="card">
        <div className="row-between" style={{ marginBottom: 14 }}>
          <div className="card-title" style={{ marginBottom: 0 }}>
            <div className="card-title-icon" style={{ background: "#ecfdf5", color: "#047857" }}>
              <Image size={15} />
            </div>
            素材操作
          </div>
          <span className="muted small">{promptRun ? `Prompt 引用：${promptRun.outputPath}` : "请先在「生产」页或「Prompt编辑」页准备 Prompt"}</span>
        </div>
        <div className="button-row">
          <div className="provider-action">
            <select value={provider} onChange={(event) => setProvider(event.target.value)}>
              {IMAGE_PROVIDER_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>{option.label}</option>
              ))}
            </select>
            <button className="primary" onClick={onGenerateAssets} disabled={loading || !promptRun}>
              {loading ? <Loader2 className="spin" size={15} /> : <Sparkles size={15} />}
              {loading ? "生成中…" : "生成素材"}
            </button>
          </div>
        </div>
      </section>

      {/* Gallery */}
      {assetRun && assetRun.files.length > 0 && (
        <section className="card">
          <div className="row-between" style={{ marginBottom: 14 }}>
            <div className="card-title" style={{ marginBottom: 0 }}>
              <div className="card-title-icon" style={{ background: "#ecfdf5", color: "#047857" }}>
                <Image size={15} />
              </div>
              生成结果 · {assetRun.files.length} 张
            </div>
            <div className="row">
              <span className="pill success">{assetRun.provider}</span>
              <span className="muted small">{formatDate(assetRun.createdAt)}</span>
            </div>
          </div>
          <div className="gallery-grid">
            {assetRun.files.map((filePath, i) => {
              const src = assetSrcMap[filePath];
              if (!src) return null;
              const name = filePath.split("/").pop() ?? filePath;
              return (
                <figure key={i} className="gallery-card" onClick={() => setLightboxSrc(src)}>
                  <img src={src} alt={name} loading="lazy" />
                  <button
                    className="gallery-download"
                    type="button"
                    title="下载素材"
                    aria-label="下载素材"
                    onClick={(event) => {
                      event.stopPropagation();
                      downloadAsset(src, name);
                    }}
                  >
                    <Download size={15} />
                  </button>
                  <div className="gallery-overlay">
                    <ZoomIn size={28} color="white" />
                  </div>
                  <figcaption>{name}</figcaption>
                </figure>
              );
            })}
          </div>
        </section>
      )}

      {/* Lightbox */}
      {lightboxSrc && (
        <div className="lightbox-backdrop" onClick={() => setLightboxSrc(null)}>
          <div className="lightbox-inner" onClick={(e) => e.stopPropagation()}>
            <img src={lightboxSrc} alt="preview" />
            <button className="lightbox-close" onClick={() => setLightboxSrc(null)}>
              <X size={16} />
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
