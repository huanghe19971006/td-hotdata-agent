import type { ProductionStatus, RiskLevel } from "../types/index";

export const MATERIAL_FIELDS = [
  ["hot_keyword", "热点主题"],
  ["context", "背景"],
  ["emotion", "情绪"],
  ["target_group", "目标人群"],
  ["demand_type", "信贷需求"],
  ["pain_point", "痛点"],
  ["hot_time_window", "营销窗口"],
  ["language_tone", "文案语气"],
  ["convert_incentive", "转化刺激"],
  ["content_form", "内容形式"],
  ["user_budget_level", "预算层级"],
  ["taboo_keyword", "合规避雷"],
  ["spread_motivation", "传播动机"],
  ["ad_format", "广告形式"],
] as const;

export const PROMPT_CN_FIELDS = [
  ["summary", "中文用途"],
  ["scene", "画面场景"],
  ["target_audience", "目标人群"],
  ["pain_point", "用户痛点"],
  ["copy_direction", "文案方向"],
] as const;

export const DIM_COLORS: Record<string, { bg: string; color: string }> = {
  male: { bg: "#dbeafe", color: "#1d4ed8" },
  female: { bg: "#fce7f3", color: "#be185d" },
  no_person: { bg: "#d1fae5", color: "#065f46" },
  family: { bg: "#fef3c7", color: "#92400e" },
  vendor: { bg: "#ede9fe", color: "#5b21b6" },
  general: { bg: "#f1f5f9", color: "#475569" },
};

export const TOPIC_LABELS = ["全部", "金融", "消费", "生活压力", "娱乐科技", "政治敏感", "其他"] as const;
export const RISK_LABELS: Record<RiskLevel, string> = { low: "低风险", medium: "中风险", high: "高风险" };
export const SOURCE_PLATFORM_FILTER_OPTIONS = [
  { value: "google", label: "Google" },
  { value: "x", label: "X" },
  { value: "facebook", label: "Facebook" },
  { value: "tiktok", label: "TikTok" },
] as const;
export const FRESHNESS_FILTER_OPTIONS = ["爆发中", "上升中", "平稳"] as const;
export const AD_FIT_FILTER_OPTIONS = ["推荐", "谨慎", "不建议"] as const;
export const CONTENT_TYPE_FILTER_OPTIONS = [
  "新闻与娱乐",
  "职业与教育",
  "汽车与交通",
  "母婴与儿童",
  "美容与个护",
  "技术",
  "旅行与交通",
  "家居生活",
  "宠物与动物",
  "购物",
  "商业与金融",
  "健康",
  "科学",
  "体育",
  "饮食",
  "游戏",
  "政治与政务",
  "法律与政府",
  "气候",
  "生活方式",
  "其他",
] as const;
export const MARKET_TAG_FILTER_OPTIONS = ["PH", "MX", "PK", "TH", "INA"] as const;
export const STATUS_LABELS: Record<ProductionStatus, string> = {
  pending: "待生产",
  selected: "已选中",
  elements_generated: "已有要素",
  prompts_generated: "已生成 Prompt",
  assets_generated: "已生成素材",
  ignored: "已忽略",
};
