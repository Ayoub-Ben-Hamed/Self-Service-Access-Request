import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv } from "vite";

// In development the UI calls /api/v1 on its own origin and Vite forwards it to the
// backend, so no CORS setup is needed. VITE_API_PROXY_TARGET changes where it forwards.
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, ".", "VITE_");
  return {
    plugins: [react()],
    server: {
      port: 5173,
      proxy: {
        "/api": { target: env.VITE_API_PROXY_TARGET || "http://127.0.0.1:8000", changeOrigin: true },
      },
    },
  };
});
