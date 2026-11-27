// Web'den crawl: sahte crawler (tests/e2e_app.py) ağa çıkmaz; CERT-EU bilerek hata verir.
import { SEED } from "./env";
import { enrollAndSignIn, expect, test } from "./support";

const panel = (page: import("@playwright/test").Page) =>
  page.locator('section[aria-label="Run a crawl"]');
const status = (page: import("@playwright/test").Page) => panel(page).locator("p[aria-live]");

test("signed in: one source, then all sources with live progress", async ({ page }) => {
  test.setTimeout(90_000);
  await enrollAndSignIn(page, "Crawl key");
  await page.goto("/health");

  // Tek kaynak.
  await page.getByRole("button", { name: "Run a crawl of CISA (ABD)" }).click();
  await expect(status(page)).toHaveText("Crawl finished. 1 new advisory.");

  // Tüm kaynaklar: düğmeler kilitlenir, ilerleme görünür.
  await page.getByRole("button", { name: "Run all sources" }).click();
  await expect(page.getByRole("button", { name: "Crawl in progress…" })).toBeDisabled();
  await expect(page.getByRole("progressbar", { name: "Crawl progress" })).toBeVisible();
  await expect(page.getByRole("button", { name: /Run a crawl of|Crawling |is queued/ }).first())
    .toBeDisabled();

  // Sürerken ikinci başlatma reddedilir (409) ve süren iş döner.
  const second = await page.evaluate(async () => {
    const r = await fetch("/api/crawls", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: "{}",
    });
    return { status: r.status, body: await r.json() };
  });
  expect(second.status).toBe(409);
  expect(second.body.detail.job.done).toBe(false);

  // Yenilenen sayfa süren işi yeniden bulur.
  await page.reload();
  await expect(page.getByRole("progressbar", { name: "Crawl progress" })).toBeVisible();

  await expect(status(page)).toHaveText("Crawl finished. 6 new advisories, 1 failed.", {
    timeout: 30_000,
  });
  const failed = panel(page).getByRole("listitem").filter({ hasText: SEED.failingSource });
  await expect(failed).toContainText("failed");
  await expect(failed).toContainText("HTTP 503 (e2e simülasyonu)");

  // Sağlık kartları yeni sonucu gösterir: başarısız kaynak üstte.
  await expect(page.locator("article").first()).toContainText(SEED.failingSource);
  await expect(page.locator("article").first()).toContainText("Failing");

  await page.getByRole("button", { name: "Dismiss crawl result" }).click();
  await expect(page.getByRole("progressbar")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Run all sources" })).toBeEnabled();
});

test("signed out: crawls cannot be started", async ({ page, request }) => {
  await page.goto("/health");
  await expect(page.getByRole("link", { name: "Sign in to run crawls" })).toBeVisible();

  const response = await request.post("/api/crawls", { data: {}, headers: { Origin: page.url().replace(/\/health$/, "") } });
  expect(response.status()).toBe(401);
});
