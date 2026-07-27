import {
    Alert as AntAlert,
    Button as AntButton,
    Descriptions,
    Divider,
    Drawer,
    Empty,
    Select,
    Space,
  Steps,
  Tag,
  Typography,
} from "antd";
import type React from "react";
import { Download, ExternalLink, FileText, Loader2, Save, Sparkles } from "lucide-react";
import type { HotdataRecord } from "../apis/api";
import { useResolvedAssetUrls } from "../hooks/useResolvedAssetUrls";
import type { AssetRun, PromptRun, StoredRun } from "../types/index";
import { DEFAULT_IMAGE_PROVIDER, IMAGE_PROVIDER_OPTIONS } from "../constants/imageProviders";
import {
  MATERIAL_FIELDS,
  productionStatusOf,
  PROMPT_CN_FIELDS,
  promptLabel,
  promptTextOf,
  recordAdElements,
  recordAdElementsCn,
  recordHotspotCn,
  riskLevelOf,
  RISK_LABELS,
  riskReasonOf,
  sourceTypeLabelOf,
  sourcePlatformLabelOf,
  sourceSiteNameOf,
  STATUS_LABELS,
  textValue,
  topicTagOf,
  formatDate,
  freshnessReasonOf,
  googleApproxTrafficOf,
  heatScoreLabelOf,
  hotspotTimeOf,
  isGoogleTrendRecord,
  isXTrendRecord,
  cardTitle,
  xTweetCountLabelOf,
} from "../utils/hotdata";

export type DrawerTabKey = "hotspot" | "elements" | "prompt" | "assets";

function numericValue(payload: Record<string, unknown> | undefined, ...keys: string[]) {
  for (const key of keys) {
    const value = payload?.[key];
    if (typeof value === "number" && Number.isFinite(value)) return value;
  }
  return 0;
}

function stringValue(payload: Record<string, unknown> | undefined, key: string) {
  const value = payload?.[key];
  return value === null || value === undefined ? "" : String(value).trim();
}

function rawJsonPreview(value: unknown) {
  if (value === null || value === undefined || value === "") return "";
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
}

function downloadAsset(src: string, name: string) {
  const link = document.createElement("a");
  link.href = src;
  link.download = name || "asset.png";
  document.body.appendChild(link);
  link.click();
  link.remove();
}

export function HotspotDetailDrawer({
  activeRecord,
  currentRun,
  currentPromptRun,
  currentAssetRun,
  drawerTab,
  setDrawerTab,
  open,
  loading = false,
  onClose,
  editablePrompt = false,
  savingPrompts = false,
  singlePromptGenerating = false,
  singleGenerating = false,
  generatingPrompts = false,
  elementsGenerating = false,
  onSavePrompts,
  onGenerateElements,
  onGeneratePrompts,
  onGenerateAssets,
  provider = DEFAULT_IMAGE_PROVIDER,
  onProviderChange,
  onUpdatePromptField,
  onUpdatePromptCnField,
  selectedPromptIndices = [],
  onTogglePromptSelection,
  onToggleAllPrompts,
  onSelectAllActivePrompts,
  onClearActivePrompts,
  canGoNext = false,
  onGoNext,
  nextLabel = "下一步",
}: {
  activeRecord: HotdataRecord | null;
  currentRun: StoredRun | null;
  currentPromptRun: PromptRun | null;
  currentAssetRun: AssetRun | null;
  drawerTab: DrawerTabKey;
  setDrawerTab: (key: DrawerTabKey) => void;
  open: boolean;
  loading?: boolean;
  onClose: () => void;
  editablePrompt?: boolean;
  savingPrompts?: boolean;
  singlePromptGenerating?: boolean;
  singleGenerating?: boolean;
  generatingPrompts?: boolean;
  elementsGenerating?: boolean;
  onSavePrompts?: () => void;
  onGenerateElements?: () => void;
  onGeneratePrompts?: () => void;
  onGenerateAssets?: () => void;
  provider?: string;
  onProviderChange?: (provider: string) => void;
  onUpdatePromptField?: (index: number, field: string, value: string) => void;
  onUpdatePromptCnField?: (index: number, field: string, value: string) => void;
  selectedPromptIndices?: number[];
  onTogglePromptSelection?: (index: number) => void;
  onToggleAllPrompts?: () => void;
  onSelectAllActivePrompts?: () => void;
  onClearActivePrompts?: () => void;
  canGoNext?: boolean;
  onGoNext?: () => void;
  nextLabel?: string;
}) {
  const activeElements = activeRecord ? recordAdElements(activeRecord) : {};
  const activeElementsCn = activeRecord ? recordAdElementsCn(activeRecord) : {};
  const sourceMetadata = activeRecord?.source_metadata as Record<string, unknown> | undefined;
  const aiPublicMetadata = activeRecord?.ai_public_metadata as Record<string, unknown> | undefined;
  const aiPublicRaw = aiPublicMetadata?.raw;
  const recordEngagement = activeRecord?.engagement as Record<string, unknown> | undefined;
  const metadataEngagement = sourceMetadata?.engagement as Record<string, unknown> | undefined;
  const socialHeat =
    (activeRecord?.social_heat as Record<string, unknown> | undefined) ||
    (sourceMetadata?.social_heat as Record<string, unknown> | undefined);
  const isSocialRecord = String(activeRecord?.source_type || "").toLowerCase() === "social";
  const sourcePlatform = String(activeRecord?.source_platform || activeRecord?.platform || "").toLowerCase();
  const isGoogleTrend = activeRecord ? isGoogleTrendRecord(activeRecord) : false;
  const isXTrend = activeRecord ? isXTrendRecord(activeRecord) : false;
  const googleApproxTraffic = activeRecord ? googleApproxTrafficOf(activeRecord) : "";
  const xTweetCount = activeRecord ? xTweetCountLabelOf(activeRecord) : "";
  const xRankingSourceRank = stringValue(sourceMetadata, "ranking_source_rank");
  const xRankingSourceUrl = stringValue(sourceMetadata, "ranking_source_url");
  const xTrendSearchUrl = stringValue(sourceMetadata, "trend_search_url");
  const xSourceRetrievedAt = stringValue(sourceMetadata, "source_retrieved_at");
  const xSourceEvidence = stringValue(sourceMetadata, "source_evidence");
  const xSupplementalSourceName = stringValue(sourceMetadata, "supplemental_source_name");
  const xSupplementalSourceUrl = stringValue(sourceMetadata, "supplemental_source_url");
  const xSupplementalSourceEvidence = stringValue(sourceMetadata, "supplemental_source_evidence");
  const primarySourceUrl = isXTrend
    ? (xTrendSearchUrl || xRankingSourceUrl)
    : String(activeRecord?.url || "").trim();
  const xRawPreview = rawJsonPreview(aiPublicRaw);
  const isRedditRecord = sourcePlatform === "reddit";
  const isYoutubeRecord = sourcePlatform === "youtube";
  const socialMetric = (key: string) => Number(socialHeat?.[key] || 0);
  const fallbackViews = numericValue(recordEngagement, "views", "view_count", "impressions", "play_count")
    || numericValue(metadataEngagement, "views", "view_count", "impressions", "play_count");
  const fallbackLikes = numericValue(recordEngagement, "likes", "like_count")
    || numericValue(metadataEngagement, "likes", "like_count");
  const fallbackUpvotes = numericValue(recordEngagement, "upvotes", "score")
    || numericValue(metadataEngagement, "upvotes", "score");
  const fallbackComments = numericValue(recordEngagement, "comments", "comment_count", "num_comments", "replies")
    || numericValue(metadataEngagement, "comments", "comment_count", "num_comments", "replies");
  const fallbackShares = numericValue(recordEngagement, "shares")
    || numericValue(metadataEngagement, "shares");
  const fallbackReposts = numericValue(recordEngagement, "reposts", "retweets", "upvotes", "score")
    || numericValue(metadataEngagement, "reposts", "retweets", "upvotes", "score");
  const fallbackDiscussionCount = fallbackComments + fallbackShares + fallbackReposts;
  const activePromptEntries = activeRecord && currentPromptRun
    ? currentPromptRun.prompts
      .map((prompt, index) => ({ prompt, index }))
      .filter(({ prompt }) => String(prompt.post_id || "") === String(activeRecord.post_id || ""))
    : [];
  const activeSelectedPromptCount = activePromptEntries.filter(({ index }) => selectedPromptIndices.includes(index)).length;
  const allPromptsSelected = !!currentPromptRun && currentPromptRun.prompts.length > 0 && selectedPromptIndices.length === currentPromptRun.prompts.length;
  const hasActivePrompt = activePromptEntries.length > 0;
  const hasActiveElements = Object.keys(activeElements).length > 0;
  const promptGenerationInFlight = singlePromptGenerating || (!hasActivePrompt && generatingPrompts);
  const promptToolbarText = promptGenerationInFlight
    ? (singlePromptGenerating ? "正在为当前热点生成 Prompt…" : "正在批量生成 Prompt…")
    : hasActivePrompt
      ? `当前已选 ${activeSelectedPromptCount} 条`
      : "当前热点暂无 Prompt";
  const activeAssets = activeRecord && currentAssetRun
    ? (currentAssetRun.assets ?? []).filter((asset) => String(asset.post_id || "") === String(activeRecord.post_id || ""))
    : [];
  const activeAssetSrcMap = useResolvedAssetUrls(activeAssets.map((asset) => String(asset.url || "")));
  const hotspotTime = activeRecord ? hotspotTimeOf(activeRecord) : null;

  return (
    <Drawer
      title={activeRecord ? textValue(cardTitle(activeRecord)) : "热点详情"}
      width={760}
      open={open}
      onClose={onClose}
    >
      {activeRecord && (
        <div className="drawer-stack">
          {loading && (
            <div className="drawer-lazy-loading" role="status" aria-live="polite">
              <Loader2 className="spin" size={18} />
              <span>加载广告要素中…</span>
            </div>
          )}
          <div className="drawer-meta-row">
            <Space wrap>
              <Tag color="blue">{topicTagOf(activeRecord)}</Tag>
              <Tag color={riskLevelOf(activeRecord) === "high" ? "red" : riskLevelOf(activeRecord) === "medium" ? "gold" : "green"}>
                {RISK_LABELS[riskLevelOf(activeRecord)]}
              </Tag>
              <Tag>{STATUS_LABELS[productionStatusOf(activeRecord)]}</Tag>
            </Space>
            {onGoNext && canGoNext && (
              <AntButton onClick={onGoNext}>
                {nextLabel}
              </AntButton>
            )}
          </div>
          <AntAlert type={riskLevelOf(activeRecord) === "high" ? "error" : riskLevelOf(activeRecord) === "medium" ? "warning" : "success"} showIcon message={riskReasonOf(activeRecord)} />

          {(() => {
            const drawerPanels: { key: DrawerTabKey; label: string; children: React.ReactNode }[] = [
              {
                key: "hotspot",
                label: "热点",
                children: (
                  <div className="drawer-tab-panel">
                    <Descriptions column={1} size="small" bordered className="hotspot-descriptions">
                      <Descriptions.Item label="来源平台">{sourcePlatformLabelOf(activeRecord, currentRun?.kind)}</Descriptions.Item>
                      <Descriptions.Item label="热点时间">{formatDate(hotspotTime || currentRun?.createdAt || "")}</Descriptions.Item>
                      {Boolean(sourceSiteNameOf(activeRecord) || activeRecord.source_url) && (
                        <Descriptions.Item label="来源站点">{textValue(sourceSiteNameOf(activeRecord) || activeRecord.source_publisher)}</Descriptions.Item>
                      )}
                      {Boolean(activeRecord.source_type) && (
                        <Descriptions.Item label="来源类型">{sourceTypeLabelOf(activeRecord, currentRun?.kind)}</Descriptions.Item>
                      )}
                      {activeRecord.source_confidence !== undefined && (
                        <Descriptions.Item label="来源可信度">{Number(activeRecord.source_confidence || 0).toFixed(2)}</Descriptions.Item>
                      )}
                      {isGoogleTrend && Boolean(googleApproxTraffic) && (
                        <Descriptions.Item label="搜索量级">{googleApproxTraffic}</Descriptions.Item>
                      )}
                      {isXTrend && Boolean(xTweetCount) && (
                        <Descriptions.Item label="相关讨论量">{xTweetCount}</Descriptions.Item>
                      )}
                      {isXTrend && Boolean(xRankingSourceRank) && (
                        <Descriptions.Item label="X榜单排名">第 {xRankingSourceRank} 位</Descriptions.Item>
                      )}
                      {isXTrend && Boolean(xRankingSourceUrl) && (
                        <Descriptions.Item label="X榜单来源">
                          <a className="source-link" href={xRankingSourceUrl} target="_blank" rel="noopener noreferrer">查看榜单 <ExternalLink size={12} /></a>
                        </Descriptions.Item>
                      )}
                      {isXTrend && Boolean(xTrendSearchUrl) && (
                        <Descriptions.Item label="X搜索链接">
                          <a className="source-link" href={xTrendSearchUrl} target="_blank" rel="noopener noreferrer">查看搜索 <ExternalLink size={12} /></a>
                        </Descriptions.Item>
                      )}
                      {isXTrend && Boolean(xSourceRetrievedAt) && (
                        <Descriptions.Item label="榜单抓取时间">{formatDate(xSourceRetrievedAt)}</Descriptions.Item>
                      )}
                      {isXTrend && Boolean(xSourceEvidence) && (
                        <Descriptions.Item label="榜单证据">{textValue(xSourceEvidence)}</Descriptions.Item>
                      )}
                      {isXTrend && Boolean(xSupplementalSourceName || xSupplementalSourceUrl || xSupplementalSourceEvidence) && (
                        <Descriptions.Item label="补充证据">
                          <Space direction="vertical" size={4}>
                            {Boolean(xSupplementalSourceName) && <Typography.Text>{xSupplementalSourceName}</Typography.Text>}
                            {Boolean(xSupplementalSourceEvidence) && <Typography.Text type="secondary">{xSupplementalSourceEvidence}</Typography.Text>}
                            {Boolean(xSupplementalSourceUrl) && (
                              <a className="source-link" href={xSupplementalSourceUrl} target="_blank" rel="noopener noreferrer">查看补充来源 <ExternalLink size={12} /></a>
                            )}
                          </Space>
                        </Descriptions.Item>
                      )}
                      {!isGoogleTrend && !isXTrend && (
                        <Descriptions.Item label="热度分">{heatScoreLabelOf(activeRecord)}</Descriptions.Item>
                      )}
                      {Boolean(activeRecord.ad_fit_label) && (
                        <Descriptions.Item label="广告适配">
                          {`${String(activeRecord.ad_fit_label)}${activeRecord.ad_fit_score !== undefined ? `（${Number(activeRecord.ad_fit_score).toFixed(0)} 分）` : ""}`}
                        </Descriptions.Item>
                      )}
                      {Boolean(activeRecord.ad_fit_reason) && (
                        <Descriptions.Item label="适配原因">{textValue(String(activeRecord.ad_fit_reason))}</Descriptions.Item>
                      )}
                      <Descriptions.Item label="时效性判断">{textValue(freshnessReasonOf(activeRecord))}</Descriptions.Item>
                      {isSocialRecord && (socialHeat || fallbackViews > 0) && (
                        <Descriptions.Item label="浏览量">
                          {(socialHeat ? socialMetric("views") : fallbackViews).toLocaleString("zh-CN")}
                        </Descriptions.Item>
                      )}
                      {isSocialRecord && isYoutubeRecord && (socialHeat ? socialMetric("likes") > 0 : fallbackLikes > 0) && (
                        <Descriptions.Item label="点赞数">
                          {(socialHeat ? socialMetric("likes") : fallbackLikes).toLocaleString("zh-CN")}
                        </Descriptions.Item>
                      )}
                      {isSocialRecord && isYoutubeRecord && (socialHeat ? socialMetric("comments") > 0 : fallbackComments > 0) && (
                        <Descriptions.Item label="评论数">
                          {(socialHeat ? socialMetric("comments") : fallbackComments).toLocaleString("zh-CN")}
                        </Descriptions.Item>
                      )}
                      {isSocialRecord && isYoutubeRecord && (socialHeat ? socialMetric("shares") > 0 : fallbackShares > 0) && (
                        <Descriptions.Item label="分享数">
                          {(socialHeat ? socialMetric("shares") : fallbackShares).toLocaleString("zh-CN")}
                        </Descriptions.Item>
                      )}
                      {isSocialRecord && isRedditRecord && fallbackViews <= 0 && (socialHeat ? socialMetric("upvotes") > 0 : fallbackUpvotes > 0) && (
                        <Descriptions.Item label="赞同数 / Score">
                          {(socialHeat ? socialMetric("upvotes") : fallbackUpvotes).toLocaleString("zh-CN")}
                        </Descriptions.Item>
                      )}
                      {isSocialRecord && (socialHeat || fallbackDiscussionCount > 0) && (
                        <Descriptions.Item label="讨论量">
                          {(socialHeat ? socialMetric("discussion_count") : fallbackDiscussionCount).toLocaleString("zh-CN")}
                        </Descriptions.Item>
                      )}
                      {isSocialRecord && socialHeat && (
                        <Descriptions.Item label="平台原始分">
                          {socialMetric("final_score").toFixed(1)}
                        </Descriptions.Item>
                      )}
                      {isSocialRecord && socialHeat && (
                        <Descriptions.Item label="增长速度">
                          {`${socialMetric("views_per_hour").toLocaleString("zh-CN", { maximumFractionDigits: 1 })} 浏览/小时，${socialMetric("discussion_per_hour").toLocaleString("zh-CN", { maximumFractionDigits: 1 })} 讨论信号/小时`}
                        </Descriptions.Item>
                      )}
                      {isSocialRecord && socialHeat && (
                        <Descriptions.Item label="final_score辅助">
                          {`${socialMetric("final_score").toFixed(1)}，贡献 ${socialMetric("final_score_assist").toFixed(1)} 分`}
                        </Descriptions.Item>
                      )}
                      {isSocialRecord && socialHeat && (
                        <Descriptions.Item label="热度拆解">
                          {`浏览 ${socialMetric("view_score").toFixed(1)} + 讨论 ${socialMetric("discussion_score").toFixed(1)} + 增长 ${socialMetric("velocity_score").toFixed(1)} + 辅助 ${socialMetric("final_score_assist").toFixed(1)}`}
                        </Descriptions.Item>
                      )}
                      <Descriptions.Item label="中文标题">{textValue(recordHotspotCn(activeRecord).title, "暂无中文增强")}</Descriptions.Item>
                      <Descriptions.Item label="中文摘要">{textValue(recordHotspotCn(activeRecord).summary, "暂无中文增强")}</Descriptions.Item>
                      <Descriptions.Item label="原文">{textValue(activeRecord.source_content)}</Descriptions.Item>
                      {Boolean(activeRecord.source_evidence) && (
                        <Descriptions.Item label="来源证据">{textValue(activeRecord.source_evidence)}</Descriptions.Item>
                      )}
                      {isXTrend && Boolean(xRawPreview) && (
                        <Descriptions.Item label="X原始数据">
                          <pre className="path-box">{xRawPreview}</pre>
                        </Descriptions.Item>
                      )}
                      {primarySourceUrl && (
                        <Descriptions.Item label="链接">
                          <a className="source-link" href={primarySourceUrl} target="_blank" rel="noopener noreferrer">查看原文 <ExternalLink size={12} /></a>
                        </Descriptions.Item>
                      )}
                    </Descriptions>
                  </div>
                ),
              },
              {
                key: "elements",
                label: "广告要素",
                children: (
                  <div className="drawer-tab-panel">
                    {hasActiveElements ? (
                      <div className="drawer-section-stack">
                        <div className="row-between drawer-toolbar">
                          <Typography.Text type="secondary" className="drawer-toolbar-text">
                            {singlePromptGenerating ? "已生成广告要素，正在生成 Prompt 中" : "已生成广告要素"}
                          </Typography.Text>
                          {editablePrompt && onGeneratePrompts && (
                            <AntButton
                              type="primary"
                              icon={singlePromptGenerating ? <Loader2 className="spin" size={14} /> : <FileText size={14} />}
                              onClick={onGeneratePrompts}
                              loading={singlePromptGenerating}
                              disabled={!hasActiveElements || hasActivePrompt || generatingPrompts || singlePromptGenerating}
                            >
                              {singlePromptGenerating ? "生成 Prompt 中" : "生成 Prompt"}
                            </AntButton>
                          )}
                        </div>
                        <div className="element-grid drawer-elements">
                          {MATERIAL_FIELDS.slice(0, 12).map(([field, label]) => (
                            <div key={field} className="element-card">
                              <div className="element-label">{label}</div>
                              <div className="element-value">{textValue(activeElementsCn[field] || activeElements[field])}</div>
                            </div>
                          ))}
                        </div>
                      </div>
                    ) : (
                      <Empty
                        description="当前热点暂无广告要素"
                        image={Empty.PRESENTED_IMAGE_SIMPLE}
                      >
                        {!loading && onGenerateElements && (
                          <AntButton
                            type="primary"
                            icon={elementsGenerating ? <Loader2 className="spin" size={14} /> : <Sparkles size={14} />}
                            onClick={onGenerateElements}
                            loading={elementsGenerating}
                          >
                            {elementsGenerating ? "生成中…" : "生成广告要素"}
                          </AntButton>
                        )}
                      </Empty>
                    )}
                  </div>
                ),
              },
              {
                key: "prompt",
                label: "Prompt",
                children: (
                  <div className="drawer-tab-panel">
                    <div className="row-between drawer-toolbar">
                      <Typography.Text type="secondary" className="drawer-toolbar-text">
                        {promptToolbarText}
                      </Typography.Text>
                      {editablePrompt && (
                        <Space wrap>
                          <AntButton onClick={onToggleAllPrompts} disabled={!currentPromptRun?.prompts.length}>
                            {allPromptsSelected ? "反选" : "全选"}
                          </AntButton>
                          <AntButton icon={savingPrompts ? <Loader2 className="spin" size={14} /> : <Save size={14} />} onClick={onSavePrompts} loading={savingPrompts} disabled={!currentPromptRun}>
                            保存 Prompt
                          </AntButton>
                          <Space.Compact>
                            <Select
                              value={provider}
                              onChange={onProviderChange}
                              options={IMAGE_PROVIDER_OPTIONS}
                              style={{ width: 220 }}
                              aria-label="生成模型"
                            />
                            <AntButton type="primary" icon={singleGenerating ? <Loader2 className="spin" size={14} /> : <Sparkles size={14} />} onClick={onGenerateAssets} loading={singleGenerating} disabled={!activeSelectedPromptCount}>
                              生成素材
                            </AntButton>
                          </Space.Compact>
                        </Space>
                      )}
                    </div>
                    {activePromptEntries.length ? (
                      <div className="prompt-item-stack">
                        {activePromptEntries.map(({ prompt, index }) => (
                          <div key={`${prompt.post_id}-${index}`} className="compare-panel">
                            <label className="editor-label">
                              <span className="prompt-editor-header">
                                {editablePrompt && (
                                  <label className="prompt-pick" aria-label="选择当前 Prompt">
                                    <input
                                      type="checkbox"
                                      checked={selectedPromptIndices.includes(index)}
                                      onChange={() => onTogglePromptSelection?.(index)}
                                    />
                                  </label>
                                )}
                                <span>中文生图 Prompt</span>
                              </span>
                              <textarea
                                className="prompt-editor"
                                value={promptTextOf(prompt)}
                                rows={8}
                                onChange={(e) => onUpdatePromptField?.(index, "general_image_prompt", e.target.value)}
                                readOnly={!editablePrompt}
                              />
                            </label>
                            <Divider />
                            <div className="compact-dl">
                              {PROMPT_CN_FIELDS.map(([field, label]) => (
                                <div key={field} className="dl-row">
                                  <dt>{label}</dt>
                                  <dd>
                                    <textarea
                                      className="inline-editor"
                                      value={textValue(prompt.prompt_cn?.[field], "")}
                                      rows={field === "summary" ? 2 : 3}
                                      onChange={(e) => onUpdatePromptCnField?.(index, field, e.target.value)}
                                      readOnly={!editablePrompt}
                                    />
                                  </dd>
                                </div>
                              ))}
                            </div>
                          </div>
                        ))}
                      </div>
                    ) : promptGenerationInFlight ? (
                      <div className="prompt-loading-state" role="status" aria-live="polite">
                        <div className="prompt-loading-hero">
                          <div className="prompt-loading-icon">
                            <Loader2 className="spin" size={20} />
                          </div>
                          <div className="prompt-loading-copy">
                            <Typography.Title level={5}>Prompt 正在生成</Typography.Title>
                            <Typography.Paragraph type="secondary">
                              我们会结合当前热点、广告要素和证据补全信息生成内容。完成后会自动回填到这里，你可以先继续查看热点或切到下一个。
                            </Typography.Paragraph>
                          </div>
                        </div>
                        <AntAlert
                          type="info"
                          showIcon
                          message={singlePromptGenerating ? "正在处理当前热点" : "正在后台批量生成，当前热点生成完成后会自动显示"}
                        />
                        <div className="prompt-loading-skeletons" aria-hidden="true">
                          <div className="prompt-skeleton-card">
                            <div className="prompt-skeleton-line prompt-skeleton-line-title" />
                            <div className="prompt-skeleton-line" />
                            <div className="prompt-skeleton-line" />
                            <div className="prompt-skeleton-line prompt-skeleton-line-short" />
                          </div>
                          <div className="prompt-skeleton-card">
                            <div className="prompt-skeleton-line prompt-skeleton-line-title" />
                            <div className="prompt-skeleton-line prompt-skeleton-line-short" />
                            <div className="prompt-skeleton-line" />
                          </div>
                        </div>
                      </div>
                    ) : (
                      <Empty description="当前热点暂无 Prompt，点击上方“生成 Prompt”即可开始" />
                    )}
                  </div>
                ),
              },
              {
                key: "assets",
                label: "素材",
                children: (
                  <div className="drawer-tab-panel">
                    <div className="row-between drawer-toolbar">
                      <Typography.Text type="secondary">
                        {currentAssetRun ? `最近生成：${formatDate(currentAssetRun.createdAt)}` : "当前热点暂无素材"}
                      </Typography.Text>
                      {currentAssetRun && <Tag color="green">{currentAssetRun.provider}</Tag>}
                    </div>
                    {activeAssets.length ? (
                      <div className="gallery-grid drawer-gallery-large">
                        {activeAssets.map((asset, index) => {
                          const src = activeAssetSrcMap[String(asset.url || "")];
                          if (!src) return null;
                          return (
                            <figure key={`${asset.url}-${index}`} className="gallery-card">
                              <img src={src} alt={textValue(asset.fileName, "asset")} />
                              <button
                                className="gallery-download"
                                type="button"
                                title="下载素材"
                                aria-label="下载素材"
                                onClick={() => downloadAsset(src, textValue(asset.fileName, "asset.png"))}
                              >
                                <Download size={15} />
                              </button>
                              <figcaption>{textValue(asset.image_prompt_dimension_id || asset.fileName, "asset")}</figcaption>
                            </figure>
                          );
                        })}
                      </div>
                    ) : (
                      <Empty description={editablePrompt ? "当前热点暂无素材，进入 Prompt 步骤点击“生成素材”即可" : "当前热点暂无素材"} />
                    )}
                  </div>
                ),
              },
            ];
            const activeIndex = Math.max(0, drawerPanels.findIndex((item) => item.key === drawerTab));
            const activePanel = drawerPanels[activeIndex] ?? drawerPanels[0];
            return (
              <>
                <Steps
                  className="drawer-steps"
                  current={activeIndex}
                  size="small"
                  items={drawerPanels.map((item) => ({ title: item.label }))}
                  onChange={(index) => {
                    const panel = drawerPanels[index];
                    if (panel) setDrawerTab(panel.key);
                  }}
                />
                <div className="drawer-step-panel">{activePanel?.children}</div>
              </>
            );
          })()}
        </div>
      )}
    </Drawer>
  );
}
