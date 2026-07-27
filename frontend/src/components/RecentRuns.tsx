import { RefreshCw } from "lucide-react";
import type { StoredRun } from "../types/index";
import { formatDate, kindLabel } from "../utils/hotdata";

export function RecentRuns({ runs }: { runs: StoredRun[] }) {
  if (!runs.length) return null;
  return (
    <section className="recent-flyout">
      <div className="recent-header">
        <span>最近运行</span>
        <RefreshCw size={13} />
      </div>
      {runs.map((run) => (
        <div key={run.id} className="recent-item">
          <div className="row-between">
            <strong style={{ fontSize: 12 }}>{kindLabel(run.kind)}</strong>
            <span className="pill" style={{ fontSize: 10 }}>{run.market.toUpperCase()}</span>
          </div>
          <div className="muted small" style={{ marginTop: 2 }}>{run.itemCount} 条 · {formatDate(run.createdAt)}</div>
        </div>
      ))}
    </section>
  );
}
