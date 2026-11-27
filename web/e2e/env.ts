// Uçtan uca testlerin ortamı: playwright.config.ts ve testler aynı sabitleri kullanır.
import os from "node:os";
import path from "node:path";

export const API_PORT = 8100;
export const WEB_PORT = 3100;
// Passkey'ler alan adı ister: tarayıcı "localhost"u kullanır, sunucular 127.0.0.1'e bağlanır.
export const ORIGIN = `http://localhost:${WEB_PORT}`;
export const API_URL = `http://127.0.0.1:${API_PORT}`;
export const REPO_ROOT = path.resolve(__dirname, "..", "..");
export const E2E_DB = path.join(os.tmpdir(), "advcrawler-e2e.db");
// CI'da `uv` PATH'te; yerelde farklıysa: E2E_UV="python -m uv" npm run test:e2e
export const UV = process.env.E2E_UV ?? "uv";

// tests/e2e_app.py tohum verisiyle aynı olmalı.
export const SEED = {
  total: 84,
  perSource: 12,
  sharedCve: "CVE-2026-50001",
  failingSource: "CERT-EU (AB)",
  manyCvesTitle: "Linux kernel update (e2e)",
  manyCvesCount: 301, // 300 + kaydın kendi CVE'si
};
