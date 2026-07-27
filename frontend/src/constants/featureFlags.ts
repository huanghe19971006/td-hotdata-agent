export const AI_FEATURES_ENABLED = String((import.meta as any).env?.VITE_AI_FEATURES_ENABLED ?? "")
  .trim()
  .toLowerCase() === "true";

export const AI_DEMO_MESSAGE = "当前演示环境缺少 AI key，未实际调用大模型。";

export async function simulateAiDemoDelay(ms = 2600): Promise<never> {
  await new Promise((resolve) => window.setTimeout(resolve, ms));
  throw new Error(AI_DEMO_MESSAGE);
}
