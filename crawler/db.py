"""SQLite kalıcılık katmanı: şema kurulumu, advisory upsert'i ve çalıştırma kaydı."""

import logging
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

from crawler import migrations
from crawler.errors import CrawlInProgressError, StorageError

logger = logging.getLogger(__name__)

SCHEMA_PATH = Path(__file__).parent / "schema.sql"

# Cron ve web API aynı dosyaya yazar; kilit bu süre boyunca beklenir, sonra hata verilir.
BUSY_TIMEOUT_SECONDS = 10.0

# Bundan uzun süren 'running' bir çalıştırmanın süreci öldürülmüş sayılır. En uzun gerçek
# çalıştırma (MSRC, ~4800 item) ~20 sn sürüyor; eşik bunun çok üstünde tutuldu.
STALE_RUN_AGE = timedelta(minutes=30)


def now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _cutoff_iso(age: timedelta) -> str:
    # started_at hep now_iso() ile (UTC, aynı biçim) yazıldığından metin karşılaştırması güvenli.
    return (datetime.now(UTC) - age).isoformat()


def connect(path: Path) -> sqlite3.Connection:
    """Veritabanını açar, şemayı kurar/yükseltir ve bağlantıyı döner."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(path, timeout=BUSY_TIMEOUT_SECONDS)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        # WAL: okuyucular (API) yazarı (crawler), yazar da okuyucuları bloklamaz.
        # Dosyaya kalıcı yazılır; her bağlantıda tekrar etmek zararsız.
        conn.execute("PRAGMA journal_mode = WAL")

        is_fresh = (
            conn.execute(
                "SELECT COUNT(*) FROM sqlite_master WHERE type = 'table' AND name = 'advisories'"
            ).fetchone()[0]
            == 0
        )
        if is_fresh:
            # schema.sql güncel şemayı kurar; geçmişi tekrar oynatmaya gerek yok.
            conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
            conn.execute(f"PRAGMA user_version = {len(migrations.MIGRATIONS)}")
    except (sqlite3.Error, OSError) as exc:
        raise StorageError(f"{path} veritabanı açılamadı: {exc}") from exc

    if not is_fresh:
        # Önce migrasyonlar: schema.sql güncel kolonlara (ör. summary) başvuran nesneler
        # içeriyor ve eski bir veritabanında bu kolonlar henüz yok.
        migrations.apply_migrations(conn)
        try:
            # Migrasyonu olmayan, sonradan eklenmiş IF NOT EXISTS nesneleri için güvenlik ağı.
            conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        except sqlite3.Error as exc:
            raise StorageError(f"{path} şeması tamamlanamadı: {exc}") from exc

    return conn


def _open_light(path: Path, *, read_only: bool) -> sqlite3.Connection:
    """Web API için hafif bağlantı: şema kurulumu/migrasyon yapmaz.

    Bunu uygulama açılışında bir kez `connect()` yapar; her istekte tekrar etmek gereksiz.
    FastAPI senkron uç noktaları thread havuzunda çalıştırdığından bağlantı thread'e bağlı
    tutulmaz; her bağlantı tek bir isteğe aittir.
    """
    try:
        conn = sqlite3.connect(path, timeout=BUSY_TIMEOUT_SECONDS, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        if read_only:
            conn.execute("PRAGMA query_only = ON")
        return conn
    except sqlite3.Error as exc:
        raise StorageError(f"{path} veritabanı açılamadı: {exc}") from exc


def connect_reader(path: Path) -> sqlite3.Connection:
    """Salt-okunur bağlantı; `query_only` yanlışlıkla yazmayı engeller."""
    return _open_light(path, read_only=True)


def connect_writer(path: Path) -> sqlite3.Connection:
    """Yazabilen hafif bağlantı (oturum ve passkey kayıtları için)."""
    return _open_light(path, read_only=False)


def close_stale_runs(conn: sqlite3.Connection, older_than: timedelta = STALE_RUN_AGE) -> int:
    """Süreci öldürülmüş, `older_than`'dan eski 'running' satırlarını 'interrupted' yapar.

    Yeni başlamış satırlara dokunmaz: o an başka bir süreç (cron veya web'den başlatılan
    crawl) gerçekten çalışıyor olabilir.
    """
    try:
        with conn:
            cursor = conn.execute(
                "UPDATE crawl_runs SET status = 'interrupted', finished_at = ? "
                "WHERE status = 'running' AND finished_at IS NULL AND started_at < ?",
                (now_iso(), _cutoff_iso(older_than)),
            )
        if cursor.rowcount:
            logger.warning(
                "%d yarım kalmış çalıştırma 'interrupted' olarak kapatıldı.", cursor.rowcount
            )
        return cursor.rowcount
    except sqlite3.Error as exc:
        raise StorageError(f"Yarım kalmış çalıştırmalar kapatılamadı: {exc}") from exc


def get_or_create_source(conn: sqlite3.Connection, slug: str, name: str, url: str) -> int:
    try:
        with conn:
            conn.execute(
                "INSERT INTO sources (slug, name, url, created_at) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(slug) DO UPDATE SET name = excluded.name, url = excluded.url",
                (slug, name, url, now_iso()),
            )
        row = conn.execute("SELECT id FROM sources WHERE slug = ?", (slug,)).fetchone()
        return row["id"]
    except sqlite3.Error as exc:
        raise StorageError(f"'{slug}' kaynağı kaydedilemedi: {exc}") from exc


def _published_key(record: dict) -> datetime:
    """Revizyon karşılaştırması için sıralama anahtarı; tarihsiz kayıt en eskisi sayılır.

    Ofsetler aynı feed içinde bile değişebiliyor (MSRC: -07:00 / -08:00, yaz saati), bu yüzden
    metin değil gerçek zaman karşılaştırılır. Ofsetsiz tarih UTC kabul edilir.
    """
    raw = record.get("published_at")
    if not raw:
        return datetime.min.replace(tzinfo=UTC)
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return datetime.min.replace(tzinfo=UTC)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def dedupe_by_link(records: list[dict]) -> list[dict]:
    """Aynı link'e sahip kayıtlardan en yeni yayın tarihlisini tutar.

    MSRC feed'i bir advisory'nin her revizyonunu ayrı item olarak yayınlıyor ve en yenisini
    başa koyuyor; feed sırasına güvenilemez. Tarihler eşitse feed'de sonra gelen kazanır.
    Çıktı, her link'in feed'de ilk göründüğü sırayı korur.
    """
    best: dict[str, dict] = {}
    for record in records:
        current = best.get(record["link"])
        if current is None or _published_key(record) >= _published_key(current):
            best[record["link"]] = record
    return list(best.values())


def upsert_advisories(conn: sqlite3.Connection, source_id: int, records: list[dict]) -> int:
    """Kayıtları `link`'e göre ekler/günceller. `first_seen` korunur; yeni kayıt sayısını döner.

    Aynı link feed'de birden fazla kez geçiyorsa yalnızca en yeni revizyon yazılır
    (`dedupe_by_link`). `link` tüm kaynaklarda tekil olduğundan, başka bir kaynağa ait bir
    link'e dokunulmaz: ilk kaydeden kaynak sahibi kalır, durum uyarı olarak loglanır.
    """
    records = dedupe_by_link(records)
    seen_at = now_iso()
    try:
        owner = {
            row["link"]: row["source_id"]
            for row in conn.execute("SELECT link, source_id FROM advisories")
        }
        foreign = [r["link"] for r in records if owner.get(r["link"], source_id) != source_id]
        if foreign:
            logger.warning(
                "%d link başka bir kaynağa ait olduğu için atlandı (ör. %s)",
                len(foreign),
                foreign[0],
            )
        new_count = sum(1 for r in records if r["link"] not in owner)

        with conn:
            conn.executemany(
                """
                INSERT INTO advisories
                    (source_id, link, title, published_at, category, advisory_code,
                     summary, first_seen, last_seen)
                VALUES
                    (:source_id, :link, :title, :published_at, :category, :advisory_code,
                     :summary, :seen_at, :seen_at)
                ON CONFLICT(link) DO UPDATE SET
                    title         = excluded.title,
                    published_at  = excluded.published_at,
                    category      = excluded.category,
                    advisory_code = excluded.advisory_code,
                    summary       = excluded.summary,
                    last_seen     = excluded.last_seen
                WHERE advisories.source_id = excluded.source_id
                """,
                [
                    {"summary": None, **r, "source_id": source_id, "seen_at": seen_at}
                    for r in records
                ],
            )
        return new_count
    except sqlite3.Error as exc:
        raise StorageError(f"Advisory kayıtları yazılamadı: {exc}") from exc


def link_to_id(conn: sqlite3.Connection, source_id: int) -> dict[str, int]:
    """Kaynağın advisory'leri için link -> id eşlemesi (CVE bağlamak için)."""
    return {
        row["link"]: row["id"]
        for row in conn.execute("SELECT id, link FROM advisories WHERE source_id = ?", (source_id,))
    }


def advisories_needing_cves(
    conn: sqlite3.Connection, source_id: int, limit: int
) -> list[sqlite3.Row]:
    """Detay belgesinden CVE'si henüz alınmamış advisory'ler, en yeniden başlayarak."""
    return conn.execute(
        "SELECT id, link FROM advisories WHERE source_id = ? AND cves_checked_at IS NULL "
        "ORDER BY julianday(published_at) DESC, id DESC LIMIT ?",
        (source_id, limit),
    ).fetchall()


def mark_cves_checked(conn: sqlite3.Connection, advisory_id: int) -> None:
    try:
        with conn:
            conn.execute(
                "UPDATE advisories SET cves_checked_at = ? WHERE id = ?", (now_iso(), advisory_id)
            )
    except sqlite3.Error as exc:
        raise StorageError(f"Advisory {advisory_id} işaretlenemedi: {exc}") from exc


def link_cves(conn: sqlite3.Connection, advisory_id: int, cve_ids: list[str]) -> int:
    """CVE'leri kaydeder ve advisory'ye bağlar; yeni kurulan bağ sayısını döner."""
    if not cve_ids:
        return 0

    try:
        with conn:
            conn.executemany(
                "INSERT INTO cves (cve_id) VALUES (?) ON CONFLICT(cve_id) DO NOTHING",
                [(cve_id,) for cve_id in cve_ids],
            )
            cursor = conn.executemany(
                """
                INSERT INTO advisory_cves (advisory_id, cve_id)
                SELECT ?, id FROM cves WHERE cve_id = ?
                ON CONFLICT DO NOTHING
                """,
                [(advisory_id, cve_id) for cve_id in cve_ids],
            )
        return cursor.rowcount
    except sqlite3.Error as exc:
        raise StorageError(f"CVE bağlantıları yazılamadı: {exc}") from exc


def start_run(
    conn: sqlite3.Connection, source_id: int, stale_after: timedelta = STALE_RUN_AGE
) -> int:
    """Çalıştırma kaydı açar; kaynak için süren bir çalıştırma varsa `CrawlInProgressError`.

    Kontrol ve ekleme tek bir `BEGIN IMMEDIATE` işleminde yapılır: yazma kilidi baştan
    alındığı için iki süreç (cron + web) aynı anda "çalışan yok" görüp ikisi de başlayamaz.
    `stale_after`'dan eski 'running' satırları engel sayılmaz (süreci ölmüş kabul edilir).
    """
    try:
        conn.execute("BEGIN IMMEDIATE")
        try:
            active = conn.execute(
                "SELECT started_at FROM crawl_runs "
                "WHERE source_id = ? AND status = 'running' AND finished_at IS NULL "
                "AND started_at >= ? ORDER BY started_at DESC LIMIT 1",
                (source_id, _cutoff_iso(stale_after)),
            ).fetchone()
            if active is not None:
                raise CrawlInProgressError(
                    f"Bu kaynak için {active['started_at']} tarihinde başlayan bir çalıştırma "
                    f"sürüyor; atlandı. {int(stale_after.total_seconds() // 60)} dakika içinde "
                    "bitmezse yarım kalmış sayılır."
                )
            cursor = conn.execute(
                "INSERT INTO crawl_runs (source_id, started_at, status) VALUES (?, ?, 'running')",
                (source_id, now_iso()),
            )
        except BaseException:
            conn.rollback()
            raise
        conn.commit()
        return cursor.lastrowid
    except sqlite3.Error as exc:
        raise StorageError(f"Çalıştırma kaydı açılamadı: {exc}") from exc


def finish_run(
    conn: sqlite3.Connection,
    run_id: int,
    status: str,
    new_count: int | None = None,
    error_message: str | None = None,
) -> None:
    try:
        with conn:
            conn.execute(
                "UPDATE crawl_runs SET finished_at = ?, status = ?, new_count = ?, "
                "error_message = ? WHERE id = ?",
                (now_iso(), status, new_count, error_message, run_id),
            )
    except sqlite3.Error as exc:
        # Asıl hatanın üstünü örtmemek için burada yükseltmiyoruz.
        logger.warning("Çalıştırma kaydı (%d) kapatılamadı: %s", run_id, exc)


def list_advisories(conn: sqlite3.Connection, source_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT title, link, published_at, category, advisory_code FROM advisories "
        "WHERE source_id = ? ORDER BY published_at DESC",
        (source_id,),
    ).fetchall()
