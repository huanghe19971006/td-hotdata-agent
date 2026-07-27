export const DEFAULT_IMAGE_PROVIDER = "gemini-3.1-flash-image-preview";

export const IMAGE_PROVIDER_OPTIONS = [
  { value: "gemini-3.1-flash-image-preview", label: "gemini-3.1-flash-image-preview" },
  { value: "gpt-image-2", label: "gpt-image-2" },
];

export function imageGenerationErrorMessage(message: unknown): string {
  const raw = String(message || "").trim();
  if (!raw) return "生成素材失败，请稍后重试。";
  const lower = raw.toLowerCase();
  if (
    lower.includes("billing_hard_limit_reached") ||
    lower.includes("billing hard limit has been reached")
  ) {
    return "OpenAI 账户已达到计费上限，当前无法使用 GPT Image 2 生成素材。请切换为 Gemini，或在 OpenAI 控制台充值/提高预算后重试。";
  }
  if (lower.includes("401") || lower.includes("unauthorized") || lower.includes("invalid api key")) {
    return "OpenAI API Key 无效或无权限，请检查配置后重试。";
  }
  if (lower.includes("429") || lower.includes("rate limit")) {
    return "模型服务请求过于频繁，请稍后重试。";
  }
  return raw;
}
