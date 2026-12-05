import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, ".", "");
  const apiTarget =
    env.VITE_API_PROXY_TARGET || env.VITE_API_URL || "http://127.0.0.1:8000";

  return {
    plugins: [react()],
    server: {
      port: 5173,
      strictPort: true,
      proxy: {
        "/api": {
          target: apiTarget,
          changeOrigin: true,
        },
        "/ivi-api": {
          target: "https://api.ivi.ru",
          changeOrigin: true,
          rewrite: (path) => path.replace(/^\/ivi-api/, ""),
        },
      },
    },
  };
});
