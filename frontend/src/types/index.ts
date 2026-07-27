export type {
  AssetRun,
  AppStateSnapshot as AppState,
  PromptRun,
  StoredRun,
} from "../apis/api";

export type DataSource =
  | "google"
  | "x"
  | "facebook"
  | "tiktok";
export type RiskLevel = "low" | "medium" | "high";
export type ProductionStatus = "pending" | "selected" | "elements_generated" | "prompts_generated" | "assets_generated" | "ignored";
