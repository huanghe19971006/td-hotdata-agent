import type { HotdataRecord } from "../apis/api";
import { CONTENT_TYPE_FILTER_OPTIONS, DIM_COLORS, STATUS_LABELS } from "../constants/hotdata";
import type { AppState, ProductionStatus, RiskLevel, StoredRun } from "../types/index";

export {
  MATERIAL_FIELDS,
  PROMPT_CN_FIELDS,
  TOPIC_LABELS,
  RISK_LABELS,
  STATUS_LABELS,
} from "../constants/hotdata";

export function formatDate(raw: string) {
  const parsed = new Date(raw);
  if (Number.isNaN(parsed.getTime())) return raw;
  return parsed.toLocaleString("zh-CN");
}
export const latestRun = (state: AppState) => state.runs[0] ?? null;

export function promptTextOf(record: Record<string, any>) {
  return record.general_image_prompt || record.image_prompt || record.prompt || record.prompt_text || JSON.stringify(record);
}

export function promptLabel(record: Record<string, any>, index: number) {
  return record.image_prompt_dimension_id || record.post_id || `Prompt ${index + 1}`;
}

export function cardTitle(record: HotdataRecord) {
  const hotspotTitle = String(record.hotspot_cn?.title || "").trim();
  if (hotspotTitle) return hotspotTitle;
  return record.title ||
    record.creative_reference_elements?.news_title ||
    record.creative_reference_elements?.social_title ||
    record.source_content || record.post_id;
}

export function textValue(value: unknown, fallback = "暂无") {
  if (value === null || value === undefined) return fallback;
  const text = String(value).trim();
  return text || fallback;
}

export function recordHotspotCn(record: HotdataRecord): Record<string, string> {
  return ((record.hotspot_cn as Record<string, string>) ?? {}) || {};
}

export function isHotspotTranslationLoading(record: HotdataRecord): boolean {
  const status = String(record.hotspot_cn_status || "").trim().toLowerCase();
  return status === "pending" || status === "processing";
}

export function hotspotTimeOf(record: HotdataRecord): string | null {
  const direct = String(record.date_posted || "").trim();
  if (direct) return direct;

  const sourceMetadata = (record.source_metadata as Record<string, unknown> | undefined) ?? {};
  const fallbackKeys = ["published_at", "publish_time", "created_at", "timestamp"];
  for (const key of fallbackKeys) {
    const value = String(sourceMetadata[key] || "").trim();
    if (value) return value;
  }
  return null;
}

export function recordAdElements(record: HotdataRecord): Record<string, any> {
  return ((record.ad_material_elements as Record<string, any>) ?? {}) || {};
}

export function recordAdElementsCn(record: HotdataRecord): Record<string, any> {
  return ((record.ad_material_elements_cn as Record<string, any>) ?? {}) || {};
}

export function kindLabel(kind: StoredRun["kind"]) {
  if (kind === "combined") return "合并热点";
  if (kind === "news") return "新闻热点";
  if (kind === "ai_public") return "公开榜单热点";
  return "TikTok热点";
}

export function dimColor(dim: string) {
  return DIM_COLORS[dim] ?? { bg: "#f1f5f9", color: "#475569" };
}

export function topicTagOf(record: HotdataRecord): string {
  const explicit = String(record.topic_tag || "").trim();
  return explicit || "其他";
}

export function riskLevelOf(record: HotdataRecord): RiskLevel {
  const explicit = String(record.risk_level || "").trim() as RiskLevel;
  return explicit === "low" || explicit === "medium" || explicit === "high" ? explicit : "low";
}

export function riskReasonOf(record: HotdataRecord): string {
  const explicit = String(record.risk_reason || "").trim();
  if (explicit) return explicit;
  const risk = riskLevelOf(record);
  if (risk === "high") return "内容包含政治、犯罪、伤亡、灾害或医疗等敏感线索。";
  if (risk === "medium") return "内容涉及通胀、利率、债务或社会压力，生成金融广告时建议人工确认表述。";
  return "未命中明显敏感内容，可正常进入生产。";
}

export function todayNewHotspotOf(record: HotdataRecord): boolean {
  return Boolean(record.today_new_hotspot);
}

export function heatScoreLabelOf(record: HotdataRecord): string {
  const explicit = String(record.heat_score_label || "").trim();
  if (explicit) return explicit;
  const score = Number(record.hot_score || 0);
  const normalized = Math.max(10, Math.min(100, Math.ceil(Math.max(score, 1) / 10) * 10));
  return String(normalized);
}

export function isGoogleTrendRecord(record: HotdataRecord): boolean {
  const platform = String(record.source_platform || record.platform || "").toLowerCase();
  const sourceName = String(record.source_name || "").toLowerCase();
  return platform === "google" || sourceName.includes("google trends");
}

export function isXTrendRecord(record: HotdataRecord): boolean {
  const platform = String(record.source_platform || record.platform || "").toLowerCase();
  return platform === "x" || platform === "twitter";
}

function hostnameOf(raw: string): string {
  const value = raw.trim();
  if (!value) return "";
  try {
    return new URL(value).hostname.replace(/^www\./, "");
  } catch {
    return "";
  }
}

function googleApproxTrafficRawOf(record: HotdataRecord): string {
  const sourceMetadata = (record.source_metadata as Record<string, unknown> | undefined) ?? {};
  return String(sourceMetadata.approx_traffic || "").trim();
}

function formatCompactTraffic(value: number, keepPlus: boolean): string {
  const suffix = keepPlus ? "+" : "";
  if (!Number.isFinite(value) || value <= 0) return "";
  if (value >= 1_000_000) {
    const compact = (value / 1_000_000).toLocaleString("zh-CN", { maximumFractionDigits: 1 });
    return `${compact.replace(/\.0$/, "")}M${suffix}`;
  }
  if (value >= 1_000) {
    const compact = (value / 1_000).toLocaleString("zh-CN", { maximumFractionDigits: 1 });
    return `${compact.replace(/\.0$/, "")}K${suffix}`;
  }
  return `${value.toLocaleString("zh-CN", { maximumFractionDigits: 0 })}${suffix}`;
}

export function googleApproxTrafficOf(record: HotdataRecord): string {
  const raw = googleApproxTrafficRawOf(record);
  if (!raw) return "";
  const value = googleApproxTrafficValueOf(record);
  if (value <= 0) return raw;
  return formatCompactTraffic(value, raw.includes("+"));
}

export function xTweetCountValueOf(record: HotdataRecord): number {
  const sourceMetadata = (record.source_metadata as Record<string, unknown> | undefined) ?? {};
  const value = Number(sourceMetadata.tweet_count || 0);
  return Number.isFinite(value) ? value : 0;
}

export function xTweetCountLabelOf(record: HotdataRecord): string {
  const value = xTweetCountValueOf(record);
  if (value <= 0) return "";
  if (value < 1_000) {
    return `${value.toLocaleString("zh-CN", { maximumFractionDigits: 1 }).replace(/\.0$/, "")}K`;
  }
  return formatCompactTraffic(value, true);
}

export function sourceSiteNameOf(record: HotdataRecord): string {
  const sourceMetadata = (record.source_metadata as Record<string, unknown> | undefined) ?? {};
  if (isXTrendRecord(record)) {
    const rankingSourceHost = hostnameOf(String(sourceMetadata.ranking_source_url || ""));
    if (rankingSourceHost) return rankingSourceHost;
  }
  const explicit = String(record.source_name || "").trim();
  if (explicit) return explicit;
  return String(record.source_publisher || "").trim();
}

export function tiktokPostsViewsOf(record: HotdataRecord): { posts: string; views: string } {
  const sourceMetadata = (record.source_metadata as Record<string, unknown> | undefined) ?? {};
  return {
    posts: String(sourceMetadata.posts || "").trim(),
    views: String(sourceMetadata.views || "").trim(),
  };
}

export function googleApproxTrafficValueOf(record: HotdataRecord): number {
  const raw = googleApproxTrafficRawOf(record).toLowerCase().replace(/,/g, "").trim();
  const match = raw.match(/(\d+(?:\.\d+)?)/);
  if (!match) return 0;
  let value = Number(match[1]);
  if (!Number.isFinite(value)) return 0;
  if (raw.includes("m")) value *= 1_000_000;
  else if (raw.includes("k")) value *= 1_000;
  else if (raw.includes("万")) value *= 10_000;
  return value;
}

export function adFitLabelOf(record: HotdataRecord): string {
  const explicit = String(record.ad_fit_label || "").trim();
  if (explicit) return explicit;
  const risk = riskLevelOf(record);
  if (risk === "high") return "不建议";
  if (risk === "medium") return "谨慎";
  return "推荐";
}

export function adFitReasonOf(record: HotdataRecord): string {
  const explicit = String(record.ad_fit_reason || "").trim();
  if (explicit) return explicit;

  const label = adFitLabelOf(record);
  const topic = topicTagOf(record);
  const contentType = contentTypeOf(record);
  const riskReason = riskReasonOf(record);

  if (label === "不建议") {
    return riskReason;
  }
  if (label === "谨慎") {
    return `该内容涉及 ${topic} / ${contentType}，投放前建议人工复核文案与场景适配性。`;
  }
  return `当前内容风险较低，且主题更适合广告转化场景，可正常进入生产。主题：${topic}；类型：${contentType}。`;
}

export function freshnessLabelOf(record: HotdataRecord): string {
  const explicit = String(record.freshness_label || "").trim();
  return explicit || "上升中";
}

export function freshnessReasonOf(record: HotdataRecord): string {
  const explicit = String(record.freshness_reason || "").trim();
  if (explicit) return explicit;
  const label = freshnessLabelOf(record);
  if (label === "爆发中") return "发布时间较近，且当前传播势能较强。";
  if (label === "已过热") return "发布时间较久，传播势能开始衰减。";
  return "仍处于近期传播窗口，但尚未进入爆发状态。";
}

function normalizeMarketTag(value: string): string {
  const normalized = value.trim().toLowerCase();
  if (!normalized) return "";
  if (normalized === "id" || normalized === "ina") return "INA";
  return normalized.toUpperCase();
}

export function marketTagOf(record: HotdataRecord, fallbackMarket?: string): string {
  const explicit = String(record.market_tag || "").trim();
  if (explicit) return normalizeMarketTag(explicit);
  const recordMarket = String(record.market || "").trim();
  if (recordMarket) return normalizeMarketTag(recordMarket);
  const adElementsMarket = String((record.ad_material_elements as Record<string, unknown> | undefined)?.market || "").trim();
  if (adElementsMarket) return normalizeMarketTag(adElementsMarket);
  return normalizeMarketTag(fallbackMarket || "") || "UNKNOWN";
}

export function contentTypeOf(record: HotdataRecord): string {
  const explicit = String(record.content_type || "").trim();
  return explicit && (CONTENT_TYPE_FILTER_OPTIONS as readonly string[]).includes(explicit) ? explicit : "其他";
}

const SOURCE_PLATFORM_LABELS: Record<string, string> = {
  ai_public: "公开榜单",
  facebook: "Facebook",
  google: "Google",
  google_news: "新闻",
  news: "新闻",
  social: "TikTok",
  tiktok: "TikTok",
  twitter: "X",
  x: "X",
};

function sourcePlatformDisplayLabel(value: string): string {
  const normalized = value.trim().toLowerCase();
  return SOURCE_PLATFORM_LABELS[normalized] || value.trim();
}

export function sourcePlatformLabelOf(record: HotdataRecord, fallbackKind?: StoredRun["kind"]) {
  const sourceType = String(record.source_type || "").trim().toLowerCase();
  if (sourceType === "social") return SOURCE_PLATFORM_LABELS.tiktok;

  const explicit = String(record.source_platform || "").trim();
  if (explicit) return sourcePlatformDisplayLabel(explicit);

  if (sourceType === "news") return SOURCE_PLATFORM_LABELS.news;
  if (sourceType === "ai_public") return SOURCE_PLATFORM_LABELS.ai_public;

  const platform = String(record.platform || "").trim().toLowerCase();
  if (platform === "news") return SOURCE_PLATFORM_LABELS.news;
  if (platform === "social") return SOURCE_PLATFORM_LABELS.tiktok;
  if (platform) return sourcePlatformDisplayLabel(platform);

  if (fallbackKind === "news") return SOURCE_PLATFORM_LABELS.news;
  if (fallbackKind === "social") return SOURCE_PLATFORM_LABELS.tiktok;
  if (fallbackKind === "ai_public") return SOURCE_PLATFORM_LABELS.ai_public;
  return fallbackKind ? sourcePlatformDisplayLabel(fallbackKind) : "hotdata";
}

export function sourceTypeLabelOf(record: HotdataRecord, fallbackKind?: StoredRun["kind"]) {
  const sourceType = String(record.source_type || "").trim().toLowerCase();
  if (sourceType === "news") return "新闻";
  if (sourceType === "social") return "TikTok";
  if (sourceType === "ai_public") return "公开榜单";

  if (fallbackKind === "news") return "新闻";
  if (fallbackKind === "social") return "TikTok";
  if (fallbackKind === "ai_public") return "公开榜单";
  if (fallbackKind === "combined") return "合并热点";
  return "未知";
}

export function productionStatusOf(record: HotdataRecord): ProductionStatus {
  const explicit = String(record.production_status || "").trim() as ProductionStatus;
  if (explicit && explicit in STATUS_LABELS) return explicit;
  return Object.keys(recordAdElements(record)).length ? "elements_generated" : "pending";
}
