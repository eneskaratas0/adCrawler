from datetime import date

import pytest

from crawler import db, queries
from crawler.queries import AdvisoryFilter


@pytest.fixture
def conn(tmp_path):
    connection = db.connect(tmp_path / "test.db")
    yield connection
    connection.close()


def add(conn, slug, link, title, published_at, summary=None, category=None, cves=()):
    source_id = db.get_or_create_source(conn, slug, slug.upper(), f"https://{slug}.example")
    db.upsert_advisories(
        conn,
        source_id,
        [
            {
                "link": link,
                "title": title,
                "summary": summary,
                "published_at": published_at,
                "category": category,
                "advisory_code": None,
            }
        ],
    )
    advisory_id = conn.execute("SELECT id FROM advisories WHERE link = ?", (link,)).fetchone()[0]
    db.link_cves(conn, advisory_id, list(cves))
    return advisory_id


def titles(result):
    return [item["title"] for item in result["items"]]


class TestFtsQuery:
    @pytest.mark.parametrize("text", ["", "   ", '"', "( - )"])
    def test_aranacak_kelime_yoksa_none(self, text):
        assert queries.fts_query(text) is None

    def test_kelimeler_tirnaklanir_son_kelime_onek(self):
        assert queries.fts_query("exchange serv") == '"exchange" "serv"*'

    def test_tirnak_kacislanir(self):
        assert queries.fts_query('a"b') == '"a""b"*'

    @pytest.mark.parametrize("text", ['" AND (', "NEAR(x", "title:foo", "-bar OR", "a*b^"])
    def test_ozel_karakterler_sozdizimi_hatasi_vermez(self, conn, text):
        add(conn, "msrc", "https://m/1", "Exchange", "2026-11-01T00:00:00+00:00")

        queries.search_advisories(conn, AdvisoryFilter(q=text))


class TestSearchAdvisories:
    def test_en_yeni_once_ofsetleri_hesaba_katarak(self, conn):
        # Metin olarak '10:00-07:00' > '09:30-08:00' ama gerçekte 17:00Z < 17:30Z.
        add(conn, "msrc", "https://m/1", "Daha eski", "2026-11-02T10:00:00-07:00")
        add(conn, "msrc", "https://m/2", "Daha yeni", "2026-11-02T09:30:00-08:00")

        result = queries.search_advisories(conn, AdvisoryFilter())

        assert titles(result) == ["Daha yeni", "Daha eski"]

    def test_arama_kaynak_ve_tarih_filtreleri_birlesir(self, conn):
        add(conn, "msrc", "https://m/1", "Exchange RCE", "2026-11-10T00:00:00+00:00")
        add(conn, "msrc", "https://m/2", "Exchange spoofing", "2026-10-01T00:00:00+00:00")
        add(conn, "cisa", "https://c/1", "Exchange alert", "2026-11-10T00:00:00+00:00")

        result = queries.search_advisories(
            conn,
            AdvisoryFilter(q="exchange", source="msrc", date_from=date(2026, 11, 1)),
        )

        assert titles(result) == ["Exchange RCE"]
        assert result["total"] == 1

    def test_tarih_araligi_uclari_dahil(self, conn):
        add(conn, "jvn", "https://j/1", "Gün başı", "2026-11-04T00:30:00+09:00")
        add(conn, "jvn", "https://j/2", "Ertesi gün", "2026-11-05T00:30:00+09:00")

        result = queries.search_advisories(
            conn, AdvisoryFilter(date_from=date(2026, 11, 4), date_to=date(2026, 11, 4))
        )

        # Kaynağın bildirdiği takvim günü esas alınır (UTC'de bu kayıt 3 Kasım olurdu).
        assert titles(result) == ["Gün başı"]

    def test_onek_aramasi_yazarken_bulur(self, conn):
        add(conn, "msrc", "https://m/1", "Microsoft Exchange Server", "2026-11-01T00:00:00Z")

        assert titles(queries.search_advisories(conn, AdvisoryFilter(q="excha"))) == [
            "Microsoft Exchange Server"
        ]

    def test_ozette_arar(self, conn):
        add(conn, "cisco", "https://x/1", "IOS XE", "2026-11-01T00:00:00Z", summary="web UI")

        assert titles(queries.search_advisories(conn, AdvisoryFilter(q="web ui"))) == ["IOS XE"]

    def test_sayfalama_toplami_degistirmez(self, conn):
        for i in range(5):
            add(conn, "msrc", f"https://m/{i}", f"A{i}", f"2026-11-0{i + 1}T00:00:00Z")

        result = queries.search_advisories(conn, AdvisoryFilter(), limit=2, offset=2)

        assert titles(result) == ["A2", "A1"]
        assert result["total"] == 5

    def test_cveler_ve_kaynak_eklenir(self, conn):
        add(conn, "msrc", "https://m/1", "A", "2026-11-01T00:00:00Z",
            cves=["CVE-2026-2", "CVE-2026-1"])

        item = queries.search_advisories(conn, AdvisoryFilter())["items"][0]

        assert item["cves"] == ["CVE-2026-1", "CVE-2026-2"]
        assert item["source"] == {"slug": "msrc", "name": "MSRC"}

    def test_tarihsiz_kayit_listeden_dusmez(self, conn):
        add(conn, "cisa", "https://c/1", "Tarihsiz", None)
        add(conn, "cisa", "https://c/2", "Tarihli", "2026-11-01T00:00:00Z")

        assert titles(queries.search_advisories(conn, AdvisoryFilter())) == ["Tarihli", "Tarihsiz"]


class TestAdvisoryAndCve:
    def test_advisory_ozetle_doner(self, conn):
        advisory_id = add(conn, "cisa", "https://c/1", "A", None, summary="özet")

        assert queries.get_advisory(conn, advisory_id)["summary"] == "özet"
        assert queries.get_advisory(conn, advisory_id + 1) is None

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            (" cve-2026-1234 ", "CVE-2026-1234"),
            ("CVE-2026-123456", "CVE-2026-123456"),
            ("CVE-2026-123", None),
            ("2026-1234", None),
            ("CVE-2026-1234; DROP", None),
        ],
    )
    def test_cve_kimligi_normalize_edilir(self, raw, expected):
        assert queries.normalize_cve_id(raw) == expected

    def test_cve_birden_fazla_kaynakta_bulunur(self, conn):
        add(conn, "msrc", "https://m/1", "MSRC", "2026-11-01T00:00:00Z", cves=["CVE-2026-1"])
        add(conn, "cisa", "https://c/1", "CISA", "2026-11-02T00:00:00Z", cves=["CVE-2026-1"])
        add(conn, "cisa", "https://c/2", "İlgisiz", "2026-11-03T00:00:00Z", cves=["CVE-2026-2"])

        cve = queries.get_cve(conn, "CVE-2026-1")

        assert [a["title"] for a in cve["advisories"]] == ["CISA", "MSRC"]
        assert queries.get_cve(conn, "CVE-2026-9") is None


class TestSourcesHealth:
    def by_slug(self, conn):
        return {s["slug"]: s for s in queries.sources_health(conn)}

    def test_hic_calismamis_kaynak_da_listelenir(self, conn):
        health = self.by_slug(conn)

        assert set(health) == {s.slug for s in queries.SOURCES}
        assert health["cisa"]["last_run"] is None
        assert health["cisa"]["advisory_count"] == 0

    def test_ardisik_hatalar_son_basariya_kadar_sayilir(self, conn):
        source_id = db.get_or_create_source(conn, "cisa", "CISA", "https://cisa.example")
        for status in ["error", "success", "error", "error"]:
            db.finish_run(conn, db.start_run(conn, source_id), status)
        db.start_run(conn, source_id)  # süren çalıştırma sayılmaz

        cisa = self.by_slug(conn)["cisa"]

        assert cisa["consecutive_failures"] == 2
        assert cisa["last_run"]["status"] == "running"
        assert cisa["last_success_at"] is not None
        assert len(cisa["recent_runs"]) == 5
