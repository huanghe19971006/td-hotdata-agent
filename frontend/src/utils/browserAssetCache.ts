import type { AssetRun, GenerateAssetsResult } from "../apis/api";

const DB_NAME = "td-hotdata-agent";
const DB_VERSION = 1;
const STORE_NAME = "generated-assets";
const MANIFEST_KEY = "td-hotdata-agent.latest-asset-run";
const BROWSER_ASSET_PREFIX = "indexeddb://generated-assets/";

type CachedAssetRow = {
  key: string;
  blob: Blob;
  createdAt: string;
  fileName: string;
  mimeType: string;
};

function openDatabase(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = window.indexedDB.open(DB_NAME, DB_VERSION);
    request.onerror = () => reject(request.error ?? new Error("Failed to open IndexedDB"));
    request.onupgradeneeded = () => {
      const database = request.result;
      if (!database.objectStoreNames.contains(STORE_NAME)) {
        database.createObjectStore(STORE_NAME, { keyPath: "key" });
      }
    };
    request.onsuccess = () => resolve(request.result);
  });
}

async function withStore<T>(
  mode: IDBTransactionMode,
  callback: (store: IDBObjectStore) => Promise<T> | T,
): Promise<T> {
  const database = await openDatabase();
  try {
    const transaction = database.transaction(STORE_NAME, mode);
    const store = transaction.objectStore(STORE_NAME);
    const result = await callback(store);
    await new Promise<void>((resolve, reject) => {
      transaction.oncomplete = () => resolve();
      transaction.onerror = () => reject(transaction.error ?? new Error("IndexedDB transaction failed"));
      transaction.onabort = () => reject(transaction.error ?? new Error("IndexedDB transaction aborted"));
    });
    return result;
  } finally {
    database.close();
  }
}

function requestToPromise<T>(request: IDBRequest<T>): Promise<T> {
  return new Promise((resolve, reject) => {
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error ?? new Error("IndexedDB request failed"));
  });
}

function normalizeFileName(asset: Record<string, any>, index: number): string {
  const raw = String(asset.file_name || asset.fileName || asset.url || `asset-${index + 1}.png`).trim();
  return raw.split("/").pop() || `asset-${index + 1}.png`;
}

function buildAssetKey(runId: string, index: number, fileName: string): string {
  const safeName = fileName.replace(/[^a-zA-Z0-9._-]+/g, "-");
  return `${BROWSER_ASSET_PREFIX}${runId}/${index}-${safeName}`;
}

async function putAssetRow(row: CachedAssetRow): Promise<void> {
  await withStore("readwrite", (store) => requestToPromise(store.put(row)));
}

async function getAssetRow(key: string): Promise<CachedAssetRow | null> {
  return withStore("readonly", async (store) => {
    const row = await requestToPromise(store.get(key) as IDBRequest<CachedAssetRow | undefined>);
    return row ?? null;
  });
}

async function deleteAssetRow(key: string): Promise<void> {
  await withStore("readwrite", (store) => requestToPromise(store.delete(key)));
}

export async function clearPersistedAssetRun(): Promise<void> {
  const raw = window.localStorage.getItem(MANIFEST_KEY);
  if (raw) {
    try {
      const assetRun = JSON.parse(raw) as AssetRun;
      await Promise.all((assetRun.files ?? []).map((key) => deleteAssetRow(String(key))));
    } catch {
      // Ignore malformed manifests and just clear the pointer.
    }
  }
  window.localStorage.removeItem(MANIFEST_KEY);
}

export async function cacheAssetRun(result: GenerateAssetsResult, promptsRef: string): Promise<AssetRun> {
  await clearPersistedAssetRun();
  const runId = `${Date.now()}`;
  const createdAt = new Date().toISOString();
  const cachedAssets = await Promise.all(
    (result.assets ?? []).map(async (asset, index) => {
      const contentBase64 = String(asset.content_base64 || "").trim();
      if (!contentBase64) {
        throw new Error("后端未返回可缓存的图片内容。");
      }
      const fileName = normalizeFileName(asset, index);
      const mimeType = String(asset.mime_type || asset.mimeType || "image/png");
      const key = buildAssetKey(runId, index, fileName);
      const blob = new Blob(
        [Uint8Array.from(atob(contentBase64), (char) => char.charCodeAt(0))],
        { type: mimeType },
      );
      await putAssetRow({
        key,
        blob,
        createdAt,
        fileName,
        mimeType,
      });
      const { content_base64: _contentBase64, ...rest } = asset;
      return {
        ...rest,
        url: key,
        fileName,
        mime_type: mimeType,
      };
    }),
  );

  const assetRun: AssetRun = {
    jobId: result.asset_job_id,
    createdAt,
    provider: result.provider,
    promptsRef,
    outputDir: "indexeddb://generated-assets",
    files: cachedAssets.map((asset) => String(asset.url || "")),
    assets: cachedAssets,
    errorMessage: null,
  };
  window.localStorage.setItem(MANIFEST_KEY, JSON.stringify(assetRun));
  return assetRun;
}

export async function loadPersistedAssetRun(): Promise<AssetRun | null> {
  const raw = window.localStorage.getItem(MANIFEST_KEY);
  if (!raw) {
    return null;
  }
  try {
    const assetRun = JSON.parse(raw) as AssetRun;
    const firstKey = String(assetRun.files?.[0] || "");
    if (!firstKey) {
      return null;
    }
    const row = await getAssetRow(firstKey);
    if (!row) {
      await clearPersistedAssetRun();
      return null;
    }
    return assetRun;
  } catch {
    await clearPersistedAssetRun();
    return null;
  }
}

export async function resolveAssetUrl(assetPath: string): Promise<string | null> {
  const normalized = assetPath.trim();
  if (!normalized) {
    return null;
  }
  if (normalized.startsWith("http://") || normalized.startsWith("https://")) {
    return normalized;
  }
  if (!normalized.startsWith(BROWSER_ASSET_PREFIX)) {
    return null;
  }
  const row = await getAssetRow(normalized);
  if (!row) {
    return null;
  }
  return URL.createObjectURL(row.blob);
}
