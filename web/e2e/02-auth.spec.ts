// Passkey girişi: gerçek CLI ile kayıt bağlantısı, Chromium'un sanal güvenlik anahtarı.
import { addVirtualKey, enrollAndSignIn, enrollmentLink, expect, test } from "./support";

const header = (page: import("@playwright/test").Page) => page.getByRole("banner");

test("enroll with a one-time link, sign out, sign back in", async ({ page }) => {
  await page.goto("/");
  await expect(header(page).getByRole("link", { name: "Sign in" })).toBeVisible();

  const { link } = await enrollAndSignIn(page, "Primary key");
  // Belirteç adres çubuğundan silinir.
  await expect(page).toHaveURL(/\/enroll$/);
  await expect(header(page).getByRole("button", { name: /Sign out/ })).toBeVisible();
  // Oturum çerezi HttpOnly: sayfa betikleri göremez.
  expect(await page.evaluate(() => document.cookie)).not.toContain("advcrawler_session");

  await header(page).getByRole("button", { name: /Sign out/ }).click();
  await expect(header(page).getByRole("link", { name: "Sign in" })).toBeVisible();

  // Kullanılmış bağlantı ikinci kez işe yaramaz.
  await page.goto(link);
  await page.getByLabel("Key name").fill("Second try");
  await page.getByRole("button", { name: "Register key" }).click();
  await expect(page.locator("p[role=alert].text-destructive")).toContainText(
    "use a fresh enrollment link",
  );

  await page.goto("/sign-in");
  await page.getByRole("button", { name: "Sign in with a passkey" }).click();
  await expect(page).toHaveURL(/\/$/);
  await expect(header(page).getByRole("button", { name: /Sign out/ })).toBeVisible();
});

test("manage keys: duplicate refused, backup added, then removed", async ({ page }) => {
  const { cdp, authenticatorId } = await enrollAndSignIn(page, "Main key");
  await page.goto("/settings/keys");
  await expect(page.getByText("Signed in with this key")).toBeVisible();

  // Aynı authenticator ikinci kez eklenemez (excludeCredentials).
  await page.getByLabel("Key name").fill("Same key again");
  await page.getByRole("button", { name: "Add key" }).click();
  await expect(page.locator("p[role=alert].text-destructive")).toHaveText(
    "This key is already registered.",
  );

  // Ayrı bir anahtar: yedek olarak eklenir, sonra silinir.
  await cdp.send("WebAuthn.removeVirtualAuthenticator", { authenticatorId });
  await addVirtualKey(page, "nfc");
  await page.reload();
  await page.getByLabel("Key name").fill("Backup key");
  await page.getByRole("button", { name: "Add key" }).click();
  const backup = page.getByRole("listitem").filter({ hasText: "Backup key" });
  await expect(backup).toBeVisible();

  await backup.getByRole("button", { name: "Remove Backup key" }).click();
  await backup.getByRole("button", { name: "Remove", exact: true }).click();
  await expect(backup).toHaveCount(0);
});

test("a key that is not touched in time explains what happened", async ({ page }) => {
  const { cdp, authenticatorId } = await enrollAndSignIn(page, "Slow key");
  await page.getByRole("banner").getByRole("button", { name: /Sign out/ }).click();
  await cdp.send("WebAuthn.setAutomaticPresenceSimulation", { authenticatorId, enabled: false });

  await page.goto("/sign-in");
  await page.evaluate(() => {
    const original = navigator.credentials.get.bind(navigator.credentials);
    navigator.credentials.get = (options) => {
      if (options?.publicKey) options.publicKey.timeout = 1500;
      return original(options);
    };
  });
  await page.getByRole("button", { name: "Sign in with a passkey" }).click();

  await expect(page.locator("p[role=alert].text-destructive")).toContainText(
    "cancelled or timed out",
    { timeout: 30_000 },
  );
});

test("an IP address shows the use-localhost warning", async ({ page, baseURL }) => {
  await page.goto(baseURL!.replace("localhost", "127.0.0.1") + "/sign-in");

  await expect(page.getByText("Use localhost for passkeys")).toBeVisible();
});

test("state-changing requests need the app's Origin, even through the proxy", async ({
  request,
}) => {
  const forged = await request.post("/api/auth/login/options", {
    headers: { Origin: "https://evil.example" },
  });
  expect(forged.status()).toBe(403);
  expect((await request.post("/api/auth/logout")).status()).toBe(403);
  expect((await request.post("/api/crawls", { data: {} })).status()).toBe(403);
});

test("the enrollment CLI prints a working link", () => {
  expect(enrollmentLink()).toMatch(/^http:\/\/localhost:\d+\/enroll#token=[A-Za-z0-9_-]{20,}$/);
});
