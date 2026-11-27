"""Uçtan uca (Playwright) testleri için API: tohum veritabanı + ağsız sahte crawler.

Üretim kodunu değiştirmez; `create_app`'e test bağımlılıkları verir. web/playwright.config.ts
bunu şöyle çalıştırır:

    uv run python tests/e2e_app.py seed <db>                  # veritabanını sıfırdan kur
    uv run uvicorn e2e_app:create --factory --app-dir tests   # API (ADVCRAWLER_DB=<db>)

CLAUDE.md: testler ağ erişimi gerektirmez — crawl'lar burada feed çekmez.
"""

import os
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from crawler import db
from crawler.api import create_app
from crawler.auth import AuthSettings
from crawler.crawl_jobs import CrawlJobs
from crawler.errors import FetchError
from crawler.sources import SOURCES, Source

# Testlerin dayandığı sabit veriler (web/e2e/fixtures.ts ile aynı).
SHARED_CVE = "CVE-2026-50001"  # üç farklı kaynakta geçer
FAILING_SOURCE = "cert-eu"  # sahte crawl'da hata verir
ADVISORIES_PER_SOURCE = 12  # 7 kaynak x 12 = 84 kayıt -> iki sayfa (50'lik)
# CERT-FR Linux çekirdeği advisory'leri binlerce CVE listeler; detay sayfası bunu sınırlamalı.
MANY_CVES_TITLE = "Linux kernel update (e2e)"
MANY_CVES = 300
# Feed özetlerinde görülen biçimler: yapı (liste, tablo, bağlantı) korunmalı; Cisco'nun iki kez
# kaçırdığı satır sonu ("&lt;br/&gt;") metin olarak görünmemeli; çalıştırılabilir içerik düşmeli.
RICH_SUMMARY = (
    "<p>CISA added <b>two</b> vulnerabilities.</p><script>alert(1)</script>"
    "<h2>Affected</h2>\n<ul>\n<li>Product A &lt;=1.2</li>\n<li>Product B</li>\n</ul>\n"
    "<table>\n<thead>\n<tr><th>CVSS</th><th>Vendor</th></tr>\n</thead>\n"
    "<tbody>\n<tr><td>9.8</td><td>Acme</td></tr>\n</tbody>\n</table>\n"
    '<p><a href="https://example.com/advisory">Vendor advisory</a> '
    '<a href="javascript:alert(2)">Bad link</a> <a href="#">Read More</a></p>'
    '<img src="https://tracker.example/pixel.gif" onerror="alert(3)">'
    "Severity: High &lt;br/&gt;Fixed in: 1.3"
)


def _records(source: Source, base: datetime) -> list[dict]:
    """Kaynak başına öngörülebilir kayıtlar: arama, CVE ve sayfalama testleri için."""
    records = []
    for i in range(ADVISORIES_PER_SOURCE):
        published = base - timedelta(days=i, hours=SOURCES.index(source))
        title = f"{source.name} advisory {i:02d}"
        summary = None
        cves = [f"CVE-2026-{60000 + SOURCES.index(source) * 100 + i}"]
        if source.slug == "msrc" and i < 3:
            title = f"CVE-2026-7000{i} Microsoft Exchange Server Remote Code Execution"
        if source.slug == "cert-fr-avis" and i == 0:
            title = "Multiples vulnérabilités dans Wireshark"
        if source.slug in ("msrc", "cisa", "cisco") and i == 1:
            cves.append(SHARED_CVE)
        if source.slug == "cert-fr-avis" and i == 1:
            title = MANY_CVES_TITLE
            cves += [f"CVE-2026-{80000 + n}" for n in range(MANY_CVES)]
        if source.slug == "cisa" and i == 0:
            summary = RICH_SUMMARY
        records.append(
            {
                "link": f"https://{sorted(source.allowed_hosts)[0]}/e2e/{source.slug}/{i}",
                "title": title,
                "summary": summary,
                "published_at": published.isoformat(),
                "category": "Alert" if source.slug == "cisa" else None,
                "advisory_code": None,
                "cves": cves,
            }
        )
    return records


def seed(path: Path) -> None:
    for suffix in ("", "-wal", "-shm"):
        Path(f"{path}{suffix}").unlink(missing_ok=True)
    conn = db.connect(path)
    try:
        base = datetime(2026, 11, 20, 12, tzinfo=UTC)
        for source in SOURCES:
            source_id = db.get_or_create_source(conn, source.slug, source.name, source.feed_url)
            records = _records(source, base)
            db.upsert_advisories(conn, source_id, records)
            ids = db.link_to_id(conn, source_id)
            for record in records:
                db.link_cves(conn, ids[record["link"]], record["cves"])
            run_id = db.start_run(conn, source_id)
            db.finish_run(conn, run_id, "success", new_count=len(records))
    finally:
        conn.close()


def fake_run_source(conn, source: Source) -> tuple[int, int]:
    """pipeline.run_source yerine: ağa çıkmaz, crawl_runs ve advisories'e gerçekten yazar."""
    source_id = db.get_or_create_source(conn, source.slug, source.name, source.feed_url)
    run_id = db.start_run(conn, source_id)
    time.sleep(0.4)  # ilerleme arayüzünün görülebilmesi için
    if source.slug == FAILING_SOURCE:
        message = "HTTP 503 (e2e simülasyonu)"
        db.finish_run(conn, run_id, "error", error_message=message)
        raise FetchError(message)
    stamp = datetime.now(UTC)
    new = db.upsert_advisories(
        conn,
        source_id,
        [
            {
                "link": f"https://{sorted(source.allowed_hosts)[0]}/e2e/new/{stamp.timestamp()}",
                "title": f"{source.name} fresh advisory",
                "published_at": stamp.isoformat(),
                "category": None,
                "advisory_code": None,
            }
        ],
    )
    db.finish_run(conn, run_id, "success", new_count=new)
    return new, 0


def create():
    """uvicorn --factory giriş noktası."""
    path = Path(os.environ["ADVCRAWLER_DB"])
    return create_app(
        path,
        AuthSettings.from_env(),
        crawl_jobs=CrawlJobs(path, runner=fake_run_source),
    )


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] != "seed":
        sys.exit("kullanım: python tests/e2e_app.py seed <db yolu>")
    seed(Path(sys.argv[2]))
    print(f"e2e veritabanı hazır: {sys.argv[2]}")
