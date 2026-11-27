import { defineConfig, devices } from "@playwright/test";

import { API_PORT, API_URL, E2E_DB, ORIGIN, REPO_ROOT, UV, WEB_PORT } from "./e2e/env";

// Uçtan uca testler: tohumlanmış geçici veritabanı + ağsız sahte crawler'lı API (8100) +
// production build'i (3100). Testler aynı veritabanını paylaşır, bu yüzden sırayla çalışır;
// dosya adlarındaki numara sırayı belirler (tarama -> giriş -> crawl).
export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI
    ? [["github"], ["html", { open: "never" }]]
    : [["list"], ["html", { open: "never" }]],
  use: {
    baseURL: ORIGIN,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  // Sanal güvenlik anahtarı (WebAuthn CDP) yalnızca Chromium'da var.
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      command:
        `${UV} run python tests/e2e_app.py seed "${E2E_DB}" && ` +
        `${UV} run --group web uvicorn e2e_app:create --factory --app-dir tests ` +
        `--host 127.0.0.1 --port ${API_PORT}`,
      cwd: REPO_ROOT,
      url: `${API_URL}/api/crawls/current`,
      env: { ADVCRAWLER_DB: E2E_DB, ADVCRAWLER_ORIGIN: ORIGIN },
      reuseExistingServer: false,
      timeout: 120_000,
    },
    {
      command: `npm run build && npm run start -- --hostname 127.0.0.1 --port ${WEB_PORT}`,
      // Node "localhost"u IPv6'ya çözebilir; hazır olma kontrolü IPv4 adresinden yapılır.
      url: `http://127.0.0.1:${WEB_PORT}`,
      env: { ADVCRAWLER_API_ORIGIN: API_URL, NEXT_DIST_DIR: ".next-e2e" },
      reuseExistingServer: false,
      timeout: 300_000,
    },
  ],
});
