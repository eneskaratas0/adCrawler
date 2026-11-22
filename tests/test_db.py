import pytest

from crawler import db


@pytest.fixture
def conn(tmp_path):
    connection = db.connect(tmp_path / "test.db")
    yield connection
    connection.close()


@pytest.fixture
def source_id(conn):
    return db.get_or_create_source(conn, "test", "Test Kaynağı", "https://example.com")


def make_record(
    link="https://example.com/a1", title="Advisory 1", published_at="2026-08-31T12:00:00Z"
):
    return {
        "link": link,
        "title": title,
        "published_at": published_at,
        "category": "Alert",
        "advisory_code": None,
    }


class TestGetOrCreateSource:
    def test_ayni_slug_ayni_id_doner(self, conn):
        first = db.get_or_create_source(conn, "cisa", "CISA", "https://cisa.gov")
        second = db.get_or_create_source(conn, "cisa", "CISA", "https://cisa.gov")

        assert first == second

    def test_ad_ve_url_guncellenir(self, conn):
        db.get_or_create_source(conn, "cisa", "Eski Ad", "https://eski.example")
        db.get_or_create_source(conn, "cisa", "Yeni Ad", "https://yeni.example")

        row = conn.execute("SELECT name, url FROM sources WHERE slug = 'cisa'").fetchone()
        assert row["name"] == "Yeni Ad"
        assert row["url"] == "https://yeni.example"


class TestUpsertAdvisories:
    def test_yeni_kayitlari_ekler(self, conn, source_id):
        records = [make_record("https://example.com/a1"), make_record("https://example.com/a2")]

        new_count = db.upsert_advisories(conn, source_id, records)

        assert new_count == 2
        assert conn.execute("SELECT COUNT(*) FROM advisories").fetchone()[0] == 2

    def test_feed_icinde_tekrarlanan_link_bir_kez_sayilir(self, conn, source_id):
        # MSRC feed'i aynı advisory'nin her revizyonunu ayrı item olarak yayınlıyor.
        records = [
            make_record("https://example.com/a1", title="İlk sürüm"),
            make_record("https://example.com/a1", title="Revizyon"),
            make_record("https://example.com/a2"),
        ]

        new_count = db.upsert_advisories(conn, source_id, records)

        assert new_count == 2
        assert conn.execute("SELECT COUNT(*) FROM advisories").fetchone()[0] == 2

    def test_tekrarlanan_linkte_en_yeni_revizyon_saklanir(self, conn, source_id):
        # Gerçek MSRC sırası: en yeni revizyon başta. Feed sırasına değil tarihe bakılmalı.
        records = [
            make_record(title="Revizyon", published_at="2026-11-19T08:00:00-08:00"),
            make_record(title="İlk sürüm", published_at="2026-11-10T08:00:00-08:00"),
        ]

        db.upsert_advisories(conn, source_id, records)

        row = conn.execute("SELECT title, published_at FROM advisories").fetchone()
        assert row["title"] == "Revizyon"
        assert row["published_at"] == "2026-11-19T08:00:00-08:00"

    def test_revizyon_karsilastirmasi_ofsetleri_hesaba_katar(self, conn, source_id):
        # Metin olarak '10:00-07:00' > '09:30-08:00' ama gerçekte 17:00Z < 17:30Z.
        records = [
            make_record(title="Daha yeni", published_at="2026-11-02T09:30:00-08:00"),
            make_record(title="Daha eski", published_at="2026-11-02T10:00:00-07:00"),
        ]

        db.upsert_advisories(conn, source_id, records)

        assert conn.execute("SELECT title FROM advisories").fetchone()["title"] == "Daha yeni"

    def test_baska_kaynagin_linki_ezilmez_ve_yeni_sayilmaz(self, conn, source_id):
        other_id = db.get_or_create_source(conn, "diger", "Diğer", "https://other.example")
        db.upsert_advisories(conn, source_id, [make_record(title="Asıl sahip")])

        new_count = db.upsert_advisories(conn, other_id, [make_record(title="Başka kaynak")])

        assert new_count == 0
        row = conn.execute("SELECT source_id, title FROM advisories").fetchone()
        assert row["source_id"] == source_id
        assert row["title"] == "Asıl sahip"

    def test_ikinci_calistirmada_mukerrer_eklemez(self, conn, source_id):
        records = [make_record()]
        db.upsert_advisories(conn, source_id, records)

        new_count = db.upsert_advisories(conn, source_id, records)

        assert new_count == 0
        assert conn.execute("SELECT COUNT(*) FROM advisories").fetchone()[0] == 1

    def test_first_seen_korunur_last_seen_guncellenir(self, conn, source_id):
        records = [make_record()]
        db.upsert_advisories(conn, source_id, records)
        before = conn.execute("SELECT first_seen, last_seen FROM advisories").fetchone()

        db.upsert_advisories(conn, source_id, records)
        after = conn.execute("SELECT first_seen, last_seen FROM advisories").fetchone()

        assert after["first_seen"] == before["first_seen"]
        assert after["last_seen"] > before["last_seen"]

    def test_baslik_degisirse_guncellenir(self, conn, source_id):
        db.upsert_advisories(conn, source_id, [make_record(title="Eski Başlık")])

        db.upsert_advisories(conn, source_id, [make_record(title="Düzeltilmiş Başlık")])

        title = conn.execute("SELECT title FROM advisories").fetchone()["title"]
        assert title == "Düzeltilmiş Başlık"


class TestCrawlRuns:
    def test_basarili_calistirma_kaydedilir(self, conn, source_id):
        run_id = db.start_run(conn, source_id)
        db.finish_run(conn, run_id, "success", new_count=5)

        row = conn.execute("SELECT * FROM crawl_runs WHERE id = ?", (run_id,)).fetchone()
        assert row["status"] == "success"
        assert row["new_count"] == 5
        assert row["error_message"] is None
        assert row["finished_at"] is not None

    def test_hata_mesaji_kaydedilir(self, conn, source_id):
        run_id = db.start_run(conn, source_id)
        db.finish_run(conn, run_id, "error", error_message="seçici bozuldu")

        row = conn.execute("SELECT * FROM crawl_runs WHERE id = ?", (run_id,)).fetchone()
        assert row["status"] == "error"
        assert row["error_message"] == "seçici bozuldu"
        assert row["new_count"] is None

    def test_yeni_calistirma_running_durumunda_baslar(self, conn, source_id):
        run_id = db.start_run(conn, source_id)

        row = conn.execute("SELECT * FROM crawl_runs WHERE id = ?", (run_id,)).fetchone()
        assert row["status"] == "running"
        assert row["finished_at"] is None
