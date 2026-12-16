import { defineConfig } from "@playwright/test";

// Browser smoke test of the main flow (module 6). Starts its own backend (fresh database,
// simulated Okta) on :8765 and a Vite dev server on :5174, so it never touches the dev
// servers or a real Okta org.
//
//   npx playwright install chromium        # once, or use an installed browser:
//   $env:PLAYWRIGHT_CHANNEL="msedge"       # (or "chrome") then
//   npm run smoke

const API_PORT = process.env.SMOKE_API_PORT ?? "8765";
const UI_PORT = 5174;

export default defineConfig({
  testDir: "e2e",
  testMatch: "*.e2e.ts",
  timeout: 60_000,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: `http://127.0.0.1:${UI_PORT}`,
    channel: process.env.PLAYWRIGHT_CHANNEL || undefined,
    trace: "retain-on-failure",
  },
  webServer: [
    {
      command: "node e2e/start-backend.mjs",
      url: `http://127.0.0.1:${API_PORT}/api/v1/health`,
      timeout: 120_000,
      reuseExistingServer: false,
      stdout: "pipe",
    },
    {
      command: `npx vite --port ${UI_PORT} --strictPort --host 127.0.0.1`,
      url: `http://127.0.0.1:${UI_PORT}`,
      timeout: 60_000,
      reuseExistingServer: false,
      env: { VITE_API_PROXY_TARGET: `http://127.0.0.1:${API_PORT}` },
    },
  ],
});
