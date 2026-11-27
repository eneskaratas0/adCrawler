// Ortak test yardımcıları: konsol/sayfa hatası denetimi, sanal güvenlik anahtarı, giriş.
import { execSync } from "node:child_process";

import { test as base, expect, type Page } from "@playwright/test";

import { E2E_DB, ORIGIN, REPO_ROOT, UV } from "./env";

// 4xx yanıtlar (bilerek denenen 401/403/409) tarayıcıda "Failed to load resource" olarak
// loglanır; bunlar beklenen davranış. Geri kalan her konsol hatası (hydration uyuşmazlığı
// dahil) ve yakalanmamış istisna testi düşürür.
const EXPECTED_CONSOLE = [/Failed to load resource: the server responded with a status of 4\d\d/];

export const test = base.extend<{ pageErrors: string[] }>({
  pageErrors: [
    async ({ page }, use) => {
      const errors: string[] = [];
      page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
      page.on("console", (m) => {
        if (m.type() === "error" && !EXPECTED_CONSOLE.some((re) => re.test(m.text()))) {
          errors.push(`console: ${m.text().slice(0, 300)}`);
        }
      });
      await use(errors);
      expect(errors, "page errors / console errors").toEqual([]);
    },
    { auto: true },
  ],
});
export { expect };

/** Chromium'un sanal güvenlik anahtarı: gerçek WebAuthn yığını, donanım yok. */
export async function addVirtualKey(page: Page, transport: "usb" | "nfc" = "usb") {
  const cdp = await page.context().newCDPSession(page);
  await cdp.send("WebAuthn.enable");
  const { authenticatorId } = await cdp.send("WebAuthn.addVirtualAuthenticator", {
    options: {
      protocol: "ctap2",
      transport,
      hasResidentKey: true,
      hasUserVerification: true,
      isUserVerified: true,
      automaticPresenceSimulation: true,
    },
  });
  return { cdp, authenticatorId };
}

/** Gerçek kurtarma CLI'ı (`advcrawler-auth enroll`) ile tek kullanımlık kayıt bağlantısı. */
export function enrollmentLink(): string {
  const out = execSync(`${UV} run advcrawler-auth --db "${E2E_DB}" enroll`, {
    cwd: REPO_ROOT,
    env: { ...process.env, ADVCRAWLER_ORIGIN: ORIGIN, PYTHONIOENCODING: "utf-8" },
    encoding: "utf-8",
  });
  const match = /(http:\/\/\S+\/enroll#token=[A-Za-z0-9_-]+)/.exec(out);
  if (!match) throw new Error(`advcrawler-auth enroll did not print a link:\n${out}`);
  return match[1];
}

/** Yeni bir sanal anahtarla kayıt olur; sayfa oturum açmış hâlde döner. */
export async function enrollAndSignIn(page: Page, label = "E2E key") {
  const key = await addVirtualKey(page);
  const link = enrollmentLink();
  await page.goto(link);
  await page.getByLabel("Key name").fill(label);
  await page.getByRole("button", { name: "Register key" }).click();
  await expect(page.getByText(/is registered and you are signed in/)).toBeVisible();
  return { ...key, link };
}

/** Sayfa genişliğinden taşan ya da içerik kenar boşluğunu aşan öğeler. */
export async function layoutSpill(page: Page): Promise<string[]> {
  return page.evaluate(() => {
    const doc = document.documentElement;
    const problems: string[] = [];
    if (doc.scrollWidth > doc.clientWidth) {
      problems.push(`page scrolls sideways by ${doc.scrollWidth - doc.clientWidth}px`);
    }
    const main = document.querySelector("main");
    if (!main) return problems;
    const limit = main.getBoundingClientRect().right - parseFloat(getComputedStyle(main).paddingRight) + 1;
    for (const el of main.querySelectorAll("*")) {
      const r = el.getBoundingClientRect();
      if (r.width === 0 || r.right <= limit) continue;
      let clipped = false;
      for (let a = el.parentElement; a && a !== main; a = a.parentElement) {
        if (["auto", "scroll", "hidden"].includes(getComputedStyle(a).overflowX)) clipped = true;
      }
      if (!clipped) problems.push(`${el.tagName.toLowerCase()} spills past the gutter`);
      if (problems.length > 3) break;
    }
    return problems;
  });
}

/** Sonuç sayısı satırı ("1–50 of 84"). */
export function resultCount(page: Page) {
  return page.locator("p[aria-live]").first();
}
