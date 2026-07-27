import { useEffect, useState } from "react";

import { resolveAssetUrl } from "../utils/browserAssetCache";

export function useResolvedAssetUrls(assetPaths: string[]) {
  const [srcMap, setSrcMap] = useState<Record<string, string>>({});
  const assetPathsKey = assetPaths.join("\n");

  useEffect(() => {
    let cancelled = false;
    const objectUrls: string[] = [];

    async function load() {
      const entries = await Promise.all(
        assetPaths.map(async (assetPath) => {
          const src = await resolveAssetUrl(assetPath);
          if (src?.startsWith("blob:")) {
            objectUrls.push(src);
          }
          return [assetPath, src] as const;
        }),
      );
      if (cancelled) {
        objectUrls.forEach((url) => URL.revokeObjectURL(url));
        return;
      }
      setSrcMap(
        Object.fromEntries(entries.filter((entry): entry is readonly [string, string] => Boolean(entry[1]))),
      );
    }

    setSrcMap({});
    void load();

    return () => {
      cancelled = true;
      objectUrls.forEach((url) => URL.revokeObjectURL(url));
    };
  }, [assetPathsKey]);

  return srcMap;
}
