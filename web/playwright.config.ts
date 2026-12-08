import { defineConfig } from "@playwright/test";
import { existsSync } from "node:fs";
import path from "node:path";

// End-to-end tests against a throwaway station on 127.0.0.1 (Phase 6, D-052). Synthetic data only.
// Run with `npm run e2e` (builds web/dist first). Chromium is downloaded once in dev and CI, never at runtime.
const PORT = 8799;
const repo = path.resolve(import.meta.dirname, "..");
const venv = [".venv/Scripts/python.exe", ".venv/bin/python"].map((p) => path.join(repo, p)).find((p) => existsSync(p));
const python = process.env.DEID_PYTHON ?? venv ?? "python";

export default defineConfig({
  testDir: "e2e",
  outputDir: "e2e/.results",
  workers: 1,
  fullyParallel: false,
  retries: 0,
  timeout: 180_000,
  expect: { timeout: 15_000 },
  reporter: [["list"]],
  globalSetup: "./e2e/global-setup.ts",
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    browserName: "chromium",
    viewport: { width: 1440, height: 900 },
    trace: "retain-on-failure",
  },
  projects: [
    { name: "flow", testMatch: /flow\.spec\.ts/ },
    { name: "screens", testMatch: /(screens|keyboard|viewer)\.spec\.ts/, dependencies: ["flow"] },
  ],
  webServer: {
    command: `"${python}" tools/e2e_serve.py ${PORT}`,
    cwd: repo,
    url: `http://127.0.0.1:${PORT}/api/health`,
    timeout: 120_000,
    reuseExistingServer: false,
    stdout: "ignore",
    stderr: "pipe",
  },
});
