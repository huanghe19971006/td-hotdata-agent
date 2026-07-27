import { useEffect, useState } from "react";

import { fetchAppState } from "./apis/api";
import { AppLayout } from "./components/AppLayout";
import { AppRouter } from "./router/AppRouter";
import type { AppState } from "./types/index";
import { loadPersistedAssetRun } from "./utils/browserAssetCache";

const DEFAULT_STATE: AppState = { runs: [], latestPromptRun: null, latestAssetRun: null };

export default function App() {
  const [state, setState] = useState<AppState>(DEFAULT_STATE);

  useEffect(() => {
    let cancelled = false;
    Promise.all([
      fetchAppState().catch(() => DEFAULT_STATE),
      loadPersistedAssetRun().catch(() => null),
    ]).then(([snapshot, persistedAssetRun]) => {
      if (!cancelled) {
        setState((prev) => ({
          ...prev,
          latestAssetRun: persistedAssetRun ?? snapshot.latestAssetRun,
          latestPromptRun: snapshot.latestPromptRun,
        }));
      }
    });
    return () => {
      cancelled = true;
    };
  }, []);
  return (
    <AppLayout>
      <AppRouter state={state} setState={setState} />
    </AppLayout>
  );
}
