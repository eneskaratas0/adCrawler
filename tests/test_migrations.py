import re
import sqlite3

import pytest

from crawler import db, migrations

# Migrasyonlardan önceki (user_version = 0) şema: summary kolonu yok, crawl_runs'ta
# 'interrupted' durumu yok.
V0_SCHEMA = """
CREATE TABLE sources (
    id INTEGER PRIMARY KEY, slug TEXT NOT NULL UNIQUE, name TEXT NOT NULL, url TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE advisories (
    id INTEGER PRIMARY KEY,
    source_id INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
    link TEXT NOT NULL UNIQUE, title TEXT NOT NULL, published_at TEXT, category TEXT,
    advisory_code TEXT, first_seen TEXT NOT NULL, last_seen TEXT NOT NULL
);
CREATE TABLE crawl_runs (
    id INTEGER PRIMARY KEY,
    source_id INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
    started_at TEXT NOT NULL, finished_at TEXT,
    status TEXT NOT NULL CHECK (status IN ('running', 'success', 'error')),
    new_count INTEGER, error_message TEXT
);
INSERT INTO sources (id, slug, name, created_at) VALUES (1, 'msrc', 'MSRC', '2026-01-01');
INSERT INTO advisories (source_id, link, title, first_seen, last_seen)
VALUES (1, 'https://example.com/a1', 'Exchange Server uzaktan kod çalıştırma',
        '2026-01-01', '2026-01-01');
"""

NEW_OBJECTS = [
    "advisories_fts",
    "advisories_fts_ai",
    "advisories_fts_ad",
    "advisories_fts_au",
    "passkey_credentials",
    "auth_sessions",
    "idx_auth_sessions_credential",
    "auth_enrollment_tokens",
]


def make_old_db(path, schema=V0_SCHEMA, version=0):
    conn = sqlite3.connect(path)
    conn.executescript(schema)
    conn.execute(f"PRAGMA user_version = {version}")
    conn.commit()
    conn.close()


def search(conn, query):
    return [
        row["title"]
        for row in conn.execute(
            "SELECT a.title FROM advisories_fts JOIN advisories a ON a.id = advisories_fts.rowid "
            "WHERE advisories_fts MATCH ? ORDER BY rank",
            (query,),
        )
    ]


def normalized_sql(conn, name):
    sql = conn.execute("SELECT sql FROM sqlite_master WHERE name = ?", (name,)).fetchone()[0]
    sql = re.sub(r"--[^\n]*", "", sql)
    return " ".join(sql.split())


class TestFreshDatabase:
    def test_guncel_surumde_ve_wal_modunda_kurulur(self, tmp_path):
        conn = db.connect(tmp_path / "yeni.db")

        assert conn.execute("PRAGMA user_version").fetchone()[0] == len(migrations.MIGRATIONS)
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        for name in NEW_OBJECTS:
            assert conn.execute(
                "SELECT 1 FROM sqlite_master WHERE name = ?", (name,)
            ).fetchone(), name
        conn.close()


class TestUpgrade:
    def test_v0_veritabani_guncel_surume_yukseltilir(self, tmp_path):
        path = tmp_path / "eski.db"
        make_old_db(path)

        conn = db.connect(path)

        assert conn.execute("PRAGMA user_version").fetchone()[0] == len(migrations.MIGRATIONS)
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(advisories)")}
        assert "summary" in columns
        conn.close()

    def test_mevcut_kayitlar_arama_indeksine_eklenir(self, tmp_path):
        path = tmp_path / "eski.db"
        make_old_db(path)

        conn = db.connect(path)

        assert search(conn, "exchange") == ["Exchange Server uzaktan kod çalıştırma"]
        conn.close()

    def test_ikinci_acilista_migrasyon_tekrar_calismaz(self, tmp_path):
        path = tmp_path / "eski.db"
        make_old_db(path)
        db.connect(path).close()

        conn = db.connect(path)

        assert migrations.apply_migrations(conn) == 0
        assert len(search(conn, "exchange")) == 1
        conn.close()

    @pytest.mark.parametrize("name", NEW_OBJECTS)
    def test_schema_sql_ve_migrasyon_ayni_nesneyi_kurar(self, tmp_path, name):
        # CLAUDE.md: şema değişikliği schema.sql + migrations.py'a birlikte yazılır.
        fresh = db.connect(tmp_path / "yeni.db")
        make_old_db(tmp_path / "eski.db")
        upgraded = db.connect(tmp_path / "eski.db")

        assert normalized_sql(fresh, name) == normalized_sql(upgraded, name)
        fresh.close()
        upgraded.close()


class TestFullTextSearch:
    @pytest.fixture
    def conn(self, tmp_path):
        connection = db.connect(tmp_path / "test.db")
        yield connection
        connection.close()

    @pytest.fixture
    def source_id(self, conn):
        return db.get_or_create_source(conn, "test", "Test", "https://example.com")

    def record(self, title, summary=None, link="https://example.com/a1"):
        return {
            "link": link,
            "title": title,
            "summary": summary,
            "published_at": "2026-11-01T00:00:00+00:00",
            "category": None,
            "advisory_code": None,
        }

    def test_baslik_ve_ozette_arar(self, conn, source_id):
        db.upsert_advisories(
            conn,
            source_id,
            [
                self.record("Cisco IOS XE", "Web UI privilege escalation"),
                self.record("Fortinet FortiOS", link="https://example.com/a2"),
            ],
        )

        assert search(conn, "privilege") == ["Cisco IOS XE"]
        assert search(conn, "fortios") == ["Fortinet FortiOS"]

    def test_aksansiz_arama_aksanli_metni_bulur(self, conn, source_id):
        db.upsert_advisories(conn, source_id, [self.record("Multiples vulnérabilités")])

        assert search(conn, "vulnerabilites") == ["Multiples vulnérabilités"]

    def test_guncellenen_baslik_indekste_guncellenir(self, conn, source_id):
        db.upsert_advisories(conn, source_id, [self.record("Eski başlık")])

        db.upsert_advisories(conn, source_id, [self.record("Düzeltilmiş başlık")])

        assert search(conn, "eski") == []
        assert search(conn, "düzeltilmiş") == ["Düzeltilmiş başlık"]

    def test_silinen_kayit_indeksten_cikar(self, conn, source_id):
        db.upsert_advisories(conn, source_id, [self.record("Silinecek advisory")])

        with conn:
            conn.execute("DELETE FROM advisories")

        assert search(conn, "silinecek") == []

    def test_indeks_butunlugu_korunur(self, conn, source_id):
        db.upsert_advisories(conn, source_id, [self.record("A", "ilk")])
        db.upsert_advisories(conn, source_id, [self.record("A", "ikinci")])
        db.upsert_advisories(conn, source_id, [self.record("A", "ikinci")])

        # FTS5'in kendi tutarlılık kontrolü; indeks içerikle uyuşmazsa hata verir.
        conn.execute("INSERT INTO advisories_fts (advisories_fts) VALUES ('integrity-check')")
