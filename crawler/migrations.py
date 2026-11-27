"""`PRAGMA user_version` tabanlı şema migrasyonları.

`schema.sql` yalnızca eksik tabloları oluşturur (CREATE TABLE IF NOT EXISTS); mevcut bir
veritabanına kolon eklemez veya kısıt değiştirmez. Bu modül o farkı kapatır.

Yeni migrasyon eklerken: MIGRATIONS listesinin SONUNA ekle, mevcutları değiştirme.
"""

import logging
import sqlite3

from crawler.errors import StorageError

logger = logging.getLogger(__name__)


def _add_summary_column(conn: sqlite3.Connection) -> None:
    """RSS description'ı saklamak için advisories.summary."""
    conn.execute("ALTER TABLE advisories ADD COLUMN summary TEXT")


def _allow_interrupted_status(conn: sqlite3.Connection) -> None:
    """crawl_runs.status CHECK kısıtına 'interrupted' ekler.

    SQLite CHECK kısıtını ALTER ile değiştiremez; tabloyu yeniden oluşturup veriyi taşırız.
    """
    conn.executescript(
        """
        CREATE TABLE crawl_runs_new (
            id            INTEGER PRIMARY KEY,
            source_id     INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
            started_at    TEXT NOT NULL,
            finished_at   TEXT,
            status        TEXT NOT NULL
                          CHECK (status IN ('running', 'success', 'error', 'interrupted')),
            new_count     INTEGER,
            error_message TEXT
        );

        INSERT INTO crawl_runs_new
            SELECT id, source_id, started_at, finished_at, status, new_count, error_message
            FROM crawl_runs;

        DROP TABLE crawl_runs;
        ALTER TABLE crawl_runs_new RENAME TO crawl_runs;

        CREATE INDEX IF NOT EXISTS idx_crawl_runs_source ON crawl_runs(source_id, started_at DESC);
        """
    )


# schema.sql'deki FTS bloğuyla birebir aynı olmalı. Her biri tek ifade: executescript
# örtük COMMIT yaptığı için migrasyonun tek işlem olmasını bozardı.
FTS_STATEMENTS = [
    """
    CREATE VIRTUAL TABLE IF NOT EXISTS advisories_fts USING fts5(
        title, summary,
        content = 'advisories', content_rowid = 'id',
        tokenize = 'unicode61 remove_diacritics 2'
    )
    """,
    """
    CREATE TRIGGER IF NOT EXISTS advisories_fts_ai AFTER INSERT ON advisories BEGIN
        INSERT INTO advisories_fts (rowid, title, summary)
        VALUES (new.id, new.title, new.summary);
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS advisories_fts_ad AFTER DELETE ON advisories BEGIN
        INSERT INTO advisories_fts (advisories_fts, rowid, title, summary)
        VALUES ('delete', old.id, old.title, old.summary);
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS advisories_fts_au AFTER UPDATE OF title, summary ON advisories
    WHEN old.title IS NOT new.title OR old.summary IS NOT new.summary BEGIN
        INSERT INTO advisories_fts (advisories_fts, rowid, title, summary)
        VALUES ('delete', old.id, old.title, old.summary);
        INSERT INTO advisories_fts (rowid, title, summary)
        VALUES (new.id, new.title, new.summary);
    END
    """,
]


def _add_fulltext_search(conn: sqlite3.Connection) -> None:
    """advisories.title + summary için FTS5 tam metin indeksi (web arayüzündeki arama).

    External-content tablo: metin advisories'te kalır, FTS yalnızca indeksi tutar ve
    tetikleyicilerle senkron kalır. Mevcut kayıtlar 'rebuild' ile indekslenir.
    """
    for statement in FTS_STATEMENTS:
        conn.execute(statement)
    conn.execute("INSERT INTO advisories_fts (advisories_fts) VALUES ('rebuild')")


def _add_passkey_credentials(conn: sqlite3.Connection) -> None:
    """Web arayüzündeki passkey (WebAuthn) girişi için kayıtlı anahtarlar.

    Yalnızca açık anahtar saklanır; özel anahtar cihazdan/güvenlik anahtarından çıkmaz.
    """
    conn.execute(PASSKEY_TABLE)


# schema.sql'deki passkey_credentials tanımıyla birebir aynı olmalı.
PASSKEY_TABLE = """
CREATE TABLE IF NOT EXISTS passkey_credentials (
    id            INTEGER PRIMARY KEY,
    credential_id BLOB NOT NULL UNIQUE,
    public_key    BLOB NOT NULL,
    sign_count    INTEGER NOT NULL DEFAULT 0,
    user_handle   BLOB NOT NULL,
    rp_id         TEXT NOT NULL,
    transports    TEXT,
    label         TEXT NOT NULL,
    created_at    TEXT NOT NULL,
    last_used_at  TEXT
)
"""


# schema.sql'deki auth_sessions / auth_enrollment_tokens tanımlarıyla birebir aynı olmalı.
AUTH_TABLES = [
    """
CREATE TABLE IF NOT EXISTS auth_sessions (
    id            INTEGER PRIMARY KEY,
    token_hash    BLOB NOT NULL UNIQUE,
    credential_id INTEGER NOT NULL REFERENCES passkey_credentials(id) ON DELETE CASCADE,
    created_at    TEXT NOT NULL,
    expires_at    TEXT NOT NULL
)
""",
    "CREATE INDEX IF NOT EXISTS idx_auth_sessions_credential ON auth_sessions(credential_id)",
    """
CREATE TABLE IF NOT EXISTS auth_enrollment_tokens (
    id         INTEGER PRIMARY KEY,
    token_hash BLOB NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    used_at    TEXT
)
""",
]


def _add_auth_tables(conn: sqlite3.Connection) -> None:
    """Passkey girişi için oturumlar ve tek kullanımlık kayıt belirteçleri."""
    for statement in AUTH_TABLES:
        conn.execute(statement)


def _add_cves_checked_at(conn: sqlite3.Connection) -> None:
    """Detay belgesinden CVE alınan kaynaklar için: advisory'nin denetlendiği an.

    NULL = henüz denetlenmedi (bir sonraki çalıştırmada denenir). Mevcut kayıtlar NULL
    başlar, böylece CERT-FR'ın eski advisory'leri de ilk çalıştırmada CVE'lerini alır.
    """
    conn.execute("ALTER TABLE advisories ADD COLUMN cves_checked_at TEXT")


# Sıra önemli: indeks = uygulanacak user_version. Asla araya ekleme yapma.
MIGRATIONS = [
    _add_summary_column,
    _allow_interrupted_status,
    _add_fulltext_search,
    _add_passkey_credentials,
    _add_auth_tables,
    _add_cves_checked_at,
]


def apply_migrations(conn: sqlite3.Connection) -> int:
    """Eksik migrasyonları sırayla uygular; uygulanan sayıyı döner."""
    try:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        pending = MIGRATIONS[version:]

        for offset, migration in enumerate(pending, start=version):
            logger.info("Migrasyon uygulanıyor: %s", migration.__name__)
            with conn:
                migration(conn)
                # PRAGMA parametre bağlamayı desteklemiyor; değer koddan geliyor.
                conn.execute(f"PRAGMA user_version = {offset + 1}")

        return len(pending)
    except sqlite3.Error as exc:
        raise StorageError(f"Şema migrasyonu başarısız: {exc}") from exc
