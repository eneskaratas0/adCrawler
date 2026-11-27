"""Tek bir kaynağı uçtan uca çalıştıran akış: fetch -> parse -> türet -> yaz -> kaydet."""

import logging
import sqlite3

from crawler import db, rss
from crawler.cve import extract_cves
from crawler.errors import CrawlerError, FetchError, ParseError
from crawler.http_client import fetch_text
from crawler.sources import Source

logger = logging.getLogger(__name__)

# Bir çalıştırmada en fazla bu kadar detay belgesi çekilir (kaynağa nazik davran, süreyi
# sınırla). Kalanlar sonraki çalıştırmalarda alınır; yeni advisory'ler önce gelir.
MAX_DETAIL_FETCHES = 50


def build_records(source: Source, xml: str) -> list[dict]:
    records = []
    items = rss.parse_feed(xml)
    for item in items:
        if not source.owns_link(item["link"]):
            logger.warning(
                "%s: kaynağa ait olmayan link atlandı (izinli host'lar: %s): %s",
                source.slug,
                ", ".join(sorted(source.allowed_hosts)),
                item["link"],
            )
            continue
        category, advisory_code = (
            source.derive_category(item["link"]) if source.derive_category else (None, None)
        )
        records.append({**item, "category": category, "advisory_code": advisory_code})
    if not records:
        # Boş sonuç hatadır: tüm link'ler reddedildiyse ya kaynak alan adı değiştirdi ya da feed
        # ele geçirildi — ikisi de sessizce "yeni advisory yok" görünmemeli.
        raise ParseError(
            f"{source.slug}: {len(items)} item'ın hiçbirinin link'i izinli host'larda değil "
            f"({', '.join(sorted(source.allowed_hosts))}) — alan adı değişmiş olabilir."
        )
    return records


def link_detail_cves(conn: sqlite3.Connection, source: Source, source_id: int) -> int:
    """Feed'i CVE vermeyen kaynakta, denetlenmemiş advisory'lerin CVE'lerini detaydan alır.

    Tek bir belge çekilemezse uyarı verilir ve advisory sonraki çalıştırmada yeniden denenir.
    Hiçbiri çekilemezse `FetchError` (sessizce "CVE yok" görünmesin). Yanıt beklenen yapıda
    değilse `ParseError` hemen yükselir: kaynak biçim değiştirmiştir.
    """
    detail = source.detail_cves
    if detail is None:
        return 0
    pending = db.advisories_needing_cves(conn, source_id, MAX_DETAIL_FETCHES)
    links = 0
    failures: list[FetchError] = []
    for row in pending:
        try:
            text = fetch_text(detail.url(row["link"]))
        except FetchError as exc:
            logger.warning("%s: detay çekilemedi, sonra denenecek: %s", source.slug, exc)
            failures.append(exc)
            continue
        links += db.link_cves(conn, row["id"], detail.parse(text))
        db.mark_cves_checked(conn, row["id"])

    if pending and len(failures) == len(pending):
        raise FetchError(
            f"{source.slug}: {len(pending)} detay belgesinin hiçbiri çekilemedi "
            f"(ilk hata: {failures[0]})"
        )
    if pending:
        logger.info(
            "%s: %d advisory detayı denetlendi, %d yeni CVE bağı",
            source.slug,
            len(pending) - len(failures),
            links,
        )
    return links


def run_source(conn: sqlite3.Connection, source: Source) -> tuple[int, int]:
    """Kaynağı çeker ve yazar; (yeni advisory, yeni CVE bağı) döner.

    Hata durumunda `crawl_runs`'a kaydeder ve `CrawlerError`'ı yeniden yükseltir —
    çağıran tarafın (CLI) diğer kaynaklara devam edip etmeyeceğine karar vermesi için.
    Kaynak için başka bir çalıştırma sürüyorsa hiçbir şey yazmadan `CrawlInProgressError`.
    """
    source_id = db.get_or_create_source(conn, source.slug, source.name, source.feed_url)
    run_id = db.start_run(conn, source_id)

    try:
        records = build_records(source, fetch_text(source.feed_url))
        new_count = db.upsert_advisories(conn, source_id, records)

        ids = db.link_to_id(conn, source_id)
        cve_links = 0
        for record in records:
            advisory_id = ids.get(record["link"])
            if advisory_id is None:
                continue
            # MSRC gibi kaynaklar CVE'yi başlıkta taşıyor, CISA ise açıklamada.
            text = f"{record.get('title') or ''} {record.get('summary') or ''}"
            cve_links += db.link_cves(conn, advisory_id, extract_cves(text))
        # Feed CVE vermiyorsa (CERT-FR): yeni ve henüz denetlenmemiş advisory'lerin detayı.
        cve_links += link_detail_cves(conn, source, source_id)

        db.finish_run(conn, run_id, "success", new_count)
        return new_count, cve_links
    except CrawlerError as exc:
        db.finish_run(conn, run_id, "error", error_message=str(exc))
        raise
    except Exception as exc:
        # Beklenmeyen hata yine traceback'le yükselir, ama çalıştırma "running" kalmasın:
        # kalırsa kaynak 30 dakika boyunca (STALE_RUN_AGE) yeni çalıştırmaya kapanırdı.
        # Web API'si uzun yaşayan bir süreç olduğundan bu, cron'dakinden daha önemli.
        db.finish_run(conn, run_id, "error", error_message=f"Beklenmeyen hata: {exc!r}")
        raise
