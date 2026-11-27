// Okuma ekranları: liste, arama, filtreler, detay, CVE sorgulama, sağlık. Oturum gerekmez.
// Crawl testlerinden önce çalışır (03-crawl veriyi değiştirir); sayılar tohum verisine dayanır.
import { SEED } from "./env";
import { expect, layoutSpill, resultCount, test } from "./support";

test.describe("advisory list", () => {
  test("lists advisories, newest first, with two pages", async ({ page }) => {
    await page.goto("/");

    await expect(resultCount(page)).toHaveText(`1–50 of ${SEED.total}`);
    await expect(page.locator("tbody tr")).toHaveCount(50);
    await expect(page.getByRole("link", { name: "Run all sources" })).toHaveCount(0);
  });

  test("search highlights matches, ignoring accents", async ({ page }) => {
    await page.goto("/");
    await page.getByLabel("Search").fill("exchange");

    await expect(page).toHaveURL(/q=exchange/);
    await expect(resultCount(page)).toHaveText("1–3 of 3");
    await expect(page.locator("tbody mark").first()).toHaveText("Exchange");

    await page.getByLabel("Search").fill("vulnerabilites");
    await expect(resultCount(page)).toHaveText("1–1 of 1");
    await expect(page.locator("tbody mark")).toHaveText("vulnérabilités");
  });

  test("keystrokes typed while the URL updates are kept", async ({ page }) => {
    test.setTimeout(120_000);
    // Yavaş bir makine gibi: render, yazmanın gerisinde kalsın. Production build'de arama
    // parametresi değişimi sunucuya gitmez; yarış penceresini ağ değil CPU açar.
    // Yarış her denemede tetiklenmez (düzeltme olmadan ~%40); 4 tur, gerilemeyi yakalama
    // olasılığını ~%87'ye çıkarır, CI'daki tek yeniden denemeyle birlikte ~%98.
    const cdp = await page.context().newCDPSession(page);
    for (let round = 1; round <= 4; round++) {
      await cdp.send("Emulation.setCPUThrottlingRate", { rate: 1 });
      await page.goto("/");
      await expect(resultCount(page)).toHaveText(`1–50 of ${SEED.total}`);
      await cdp.send("Emulation.setCPUThrottlingRate", { rate: 6 });
      const box = page.getByLabel("Search");
      await box.click();
      await page.keyboard.type("exch", { delay: 40 });
      await page.waitForTimeout(330); // gecikmeli arama ateşlendi, gezinme sürüyor
      await page.keyboard.type("ange", { delay: 40 });

      await expect(page, `round ${round}`).toHaveURL(/q=exchange/, { timeout: 15_000 });
      await expect(box, `round ${round}`).toHaveValue("exchange");
    }
  });

  test("filters and pages go into history; Back restores them", async ({ page }) => {
    await page.goto("/");
    await page.getByRole("button", { name: "Next page" }).click();
    await expect(resultCount(page)).toHaveText(`51–${SEED.total} of ${SEED.total}`);

    await page.getByRole("combobox", { name: "Source" }).click();
    await page.getByRole("option", { name: "CISA (ABD)" }).click();
    await expect(page).toHaveURL(/source=cisa/);
    await expect(resultCount(page)).toHaveText(`1–${SEED.perSource} of ${SEED.perSource}`);

    await page.goBack();
    await expect(resultCount(page)).toHaveText(`51–${SEED.total} of ${SEED.total}`);
    await page.goBack();
    await expect(resultCount(page)).toHaveText(`1–50 of ${SEED.total}`);
  });

  test("a page past the end offers the last page", async ({ page }) => {
    await page.goto("/?page=99");
    await expect(resultCount(page)).toHaveText("Page 99 is past the last page (2).");

    await page.getByRole("button", { name: "Go to last page" }).click();
    await expect(resultCount(page)).toHaveText(`51–${SEED.total} of ${SEED.total}`);
  });
});

test.describe("advisory detail", () => {
  test("shows the summary with its structure, safely, and links back", async ({ page }) => {
    let dialog = false;
    page.on("dialog", (d) => {
      dialog = true;
      void d.dismiss();
    });
    await page.goto("/?source=cisa");
    await page.getByRole("link", { name: "CISA (ABD) advisory 00" }).click();

    await expect(page.getByRole("heading", { level: 1 })).toHaveText("CISA (ABD) advisory 00");
    // Feed özetindeki HTML çalıştırılmaz; izinli yapı (liste, tablo, bağlantı) korunur.
    const summary = page.locator("section", { has: page.getByRole("heading", { name: "Summary" }) });
    await expect(summary.getByText("CISA added two vulnerabilities.")).toBeVisible();
    await expect(summary.getByRole("heading", { name: "Affected" })).toBeVisible();
    await expect(summary.getByRole("listitem")).toHaveText(["Product A <=1.2", "Product B"]);
    await expect(summary.getByRole("cell", { name: "Acme" })).toBeVisible();
    const vendorLink = summary.getByRole("link", { name: "Vendor advisory" });
    await expect(vendorLink).toHaveAttribute("href", "https://example.com/advisory");
    await expect(vendorLink).toHaveAttribute("target", "_blank");
    await expect(vendorLink).toHaveAttribute("rel", "noopener noreferrer");
    // Kaynak sitenin betiğine bağlı düğmeler (javascript:, "#") metinleriyle birlikte atılır.
    await expect(summary.getByText("Bad link")).toHaveCount(0);
    await expect(summary.getByText("Read More")).toHaveCount(0);
    await expect(summary.locator("img, script")).toHaveCount(0);
    // İki kez kaçırılmış satır sonu metin olarak görünmez, satır sonu olur.
    await expect(summary).not.toContainText("<br");
    await expect(summary.getByText(/Fixed in: 1\.3/)).toBeVisible();
    expect(dialog).toBe(false);
    // Düğme görünümlü gezinme gerçek bir bağlantıdır (role=button değil).
    await expect(page.getByRole("link", { name: "All advisories" })).toBeVisible();
    await expect(page.getByRole("link", { name: /Read at CISA/ })).toHaveAttribute(
      "target",
      "_blank",
    );
  });

  test("an advisory with hundreds of CVEs shows a preview, then all", async ({ page }) => {
    await page.goto("/?q=" + encodeURIComponent("Linux kernel update"));
    await page.getByRole("link", { name: SEED.manyCvesTitle }).click();

    const badges = page.locator("aside").getByRole("link", { name: /^CVE-/ });
    await expect(badges).toHaveCount(60);
    await page.getByRole("button", { name: `Show all ${SEED.manyCvesCount} CVEs` }).click();
    await expect(badges).toHaveCount(SEED.manyCvesCount);
    await page.getByRole("button", { name: "Show fewer" }).click();
    await expect(badges).toHaveCount(60);
  });

  test("an unknown id says so", async ({ page }) => {
    await page.goto("/advisories/999999");
    await expect(page.getByText("There is no advisory with id 999999.")).toBeVisible();
  });
});

test.describe("CVE lookup", () => {
  test("validates input, finds a CVE across sources, remembers lookups", async ({ page }) => {
    await page.goto("/cves");
    await page.getByRole("button", { name: "Look up" }).click();
    await expect(page.getByText("Enter a CVE id.")).toBeVisible();

    await page.getByLabel("CVE id").fill("cve-2026-1");
    await page.getByRole("button", { name: "Look up" }).click();
    await expect(page.getByText("Use the form CVE-2026-1234.")).toBeVisible();

    await page.getByLabel("CVE id").fill(` ${SEED.sharedCve.toLowerCase()} `);
    await page.getByRole("button", { name: "Look up" }).click();
    await expect(page).toHaveURL(new RegExp(`/cves/${SEED.sharedCve}$`));
    await expect(page.getByRole("heading", { level: 1 })).toContainText(
      "in 3 advisories from 3 sources",
    );

    await page.goto("/cves/CVE-1999-0001");
    await expect(page.getByText("CVE-1999-0001 is not in any collected advisory")).toBeVisible();

    await page.goto("/cves");
    await expect(page.getByText("Recent lookups")).toBeVisible();
    await expect(page.getByRole("link", { name: SEED.sharedCve })).toBeVisible();
  });
});

test.describe("crawl health", () => {
  test("shows every source and asks signed-out users to sign in", async ({ page }) => {
    await page.goto("/health");

    await expect(page.locator("article")).toHaveCount(7);
    await expect(page.getByRole("link", { name: "Sign in to run crawls" })).toBeVisible();
    await expect(page.getByRole("button", { name: /Run a crawl of/ })).toHaveCount(0);
  });
});

test.describe("layout", () => {
  for (const viewport of [
    { name: "phone", width: 390, height: 844 },
    { name: "desktop", width: 1440, height: 900 },
  ]) {
    test(`nothing spills sideways on ${viewport.name}`, async ({ page }) => {
      await page.setViewportSize(viewport);
      for (const path of ["/", "/?q=exchange", "/cves/" + SEED.sharedCve, "/health", "/sign-in"]) {
        await page.goto(path);
        await expect(page.locator("main")).not.toBeEmpty();
        await page.waitForLoadState("networkidle");
        expect(await layoutSpill(page), path).toEqual([]);
      }
    });
  }
});
