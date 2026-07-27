import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "");
  const apiTarget = (env.VITE_API_BASE || "http://127.0.0.1:28603").replace(/\/$/, "");
  const proxyConfig = {
    target: apiTarget,
    changeOrigin: true,
  };

  return {
    plugins: [react()],
    server: {
      host: true,
      port: 5173,
      proxy: {
        "/hotdata": proxyConfig,
        "/prompts": proxyConfig,
        "/assets": proxyConfig,
        "/asset-records": proxyConfig,
        "/app": proxyConfig,
      },
    },
    // Production: served by FastAPI as static files, so relative paths work fine.
    build: {
      outDir: "dist",
      emptyOutDir: true,
    },
  };
});
