from pathlib import Path

import pytest

from crawler import cert_fr, db, pipeline, sources
from crawler.errors import FetchError, ParseError

FIXTURES = Path(__file__).parent / "fixtures"
AVIS = sources.BY_SLUG["cert-fr-avis"]
BASE = "https://www.cert.cyber.gouv.fr/avis"

# Gerçek CERT-FR yanıtları (CERTFR-2026-AVI-1547: 5 CVE, CERTFR-2026-AVI-1602: CVE yok).
WITH_CVES = (FIXTURES / "certfr_avis_cves.json").read_text(encoding="utf-8")
NO_CVES = (FIXTURES / "certfr_avis_no_cves.json").read_text(encoding="utf-8")
EXPECTED = [
    "CVE-2026-133275",
    "CVE-2026-133303",
    "CVE-2026-133311",
    "CVE-2026-133323",
    "CVE-2026-133324",
]


def feed(*refs: str) -> str:
    """CERT-FR avis feed'i biçiminde, özetinde CVE olmayan küçük bir RSS."""
    items = "".join(
        f"<item><title>Multiples vulnérabilités ({ref})</title><link>{BASE}/{ref}/</link>"
        f"<description>Aucune référence CVE ici.</description>"
        f"<pubDate>Mon, 17 Nov 2026 00:00:00 +0000</pubDate></item>"
        for ref in refs
    )
    return f'<?xml version="1.0"?><rss version="2.0"><channel>{items}</channel></rss>'


class TestParse:
    def test_json_url_link_uzerinden_uretilir(self):
        assert cert_fr.detail_json_url(f"{BASE}/CERTFR-2026-AVI-1547/") == (
            f"{BASE}/CERTFR-2026-AVI-1547/json/"
        )
        assert cert_fr.detail_json_url(f"{BASE}/CERTFR-2026-AVI-1547") == (
            f"{BASE}/CERTFR-2026-AVI-1547/json/"
        )

    def test_gercek_yanittan_cveler(self):
        assert cert_fr.parse_detail_cves(WITH_CVES) == EXPECTED

    def test_cvesiz_advisory_bos_liste(self):
        # Boş sonuç burada hata değil: bazı advisory'lerin gerçekten CVE'si yok.
        assert cert_fr.parse_detail_cves(NO_CVES) == []

    def test_gecersiz_ve_tekrarlanan_kayitlar_ayiklanir(self):
        text = (
            '{"cves": [{"name": "cve-2026-1234"}, {"name": "CVE-2026-1234"}, '
            '{"name": "not-a-cve"}, {"url": "x"}, "CVE-2026-9999"]}'
        )
        assert cert_fr.parse_detail_cves(text) == ["CVE-2026-1234"]

    @pytest.mark.parametrize(
        "text", ["<html>bakım</html>", '{"reference": "x"}', '{"cves": 3}', "[]"]
    )
    def test_beklenmeyen_yapi_parse_error(self, text):
        with pytest.raises(ParseError):
            cert_fr.parse_detail_cves(text)


@pytest.fixture
def conn(tmp_path):
    connection = db.connect(tmp_path / "t.db")
    yield connection
    connection.close()


def fake_network(monkeypatch, responses: dict[str, str | Exception]):
    """URL -> yanıt ya da hata; çağrılan URL'leri kaydeder."""
    calls: list[str] = []

    def fetch(url):
        calls.append(url)
        value = responses[url]
        if isinstance(value, Exception):
            raise value
        return value

    monkeypatch.setattr(pipeline, "fetch_text", fetch)
    return calls


def cves_of(conn, ref):
    return [
        row[0]
        for row in conn.execute(
            "SELECT c.cve_id FROM advisory_cves ac JOIN cves c ON c.id = ac.cve_id "
            "JOIN advisories a ON a.id = ac.advisory_id WHERE a.link = ? ORDER BY c.cve_id",
            (f"{BASE}/{ref}/",),
        )
    ]


class TestPipeline:
    def test_detaydan_cveler_baglanir(self, conn, monkeypatch):
        fake_network(
            monkeypatch,
            {
                AVIS.feed_url: feed("CERTFR-2026-AVI-1547", "CERTFR-2026-AVI-1602"),
                f"{BASE}/CERTFR-2026-AVI-1547/json/": WITH_CVES,
                f"{BASE}/CERTFR-2026-AVI-1602/json/": NO_CVES,
            },
        )

        new_count, cve_links = pipeline.run_source(conn, AVIS)

        assert new_count == 2
        assert cve_links == 5
        assert cves_of(conn, "CERTFR-2026-AVI-1547") == EXPECTED
        assert cves_of(conn, "CERTFR-2026-AVI-1602") == []

    def test_denetlenen_advisory_tekrar_cekilmez(self, conn, monkeypatch):
        responses = {
            AVIS.feed_url: feed("CERTFR-2026-AVI-1547"),
            f"{BASE}/CERTFR-2026-AVI-1547/json/": WITH_CVES,
        }
        fake_network(monkeypatch, responses)
        pipeline.run_source(conn, AVIS)

        calls = fake_network(monkeypatch, responses)
        pipeline.run_source(conn, AVIS)

        assert calls == [AVIS.feed_url]  # yalnızca feed; detay yeniden istenmedi

    def test_tek_detay_cekilemezse_calistirma_basarili_ve_sonra_yeniden_denenir(
        self, conn, monkeypatch
    ):
        fake_network(
            monkeypatch,
            {
                AVIS.feed_url: feed("CERTFR-2026-AVI-1547", "CERTFR-2026-AVI-1602"),
                f"{BASE}/CERTFR-2026-AVI-1547/json/": FetchError("HTTP 503"),
                f"{BASE}/CERTFR-2026-AVI-1602/json/": NO_CVES,
            },
        )
        pipeline.run_source(conn, AVIS)
        assert conn.execute("SELECT status FROM crawl_runs").fetchone()[0] == "success"
        assert cves_of(conn, "CERTFR-2026-AVI-1547") == []

        calls = fake_network(
            monkeypatch,
            {
                AVIS.feed_url: feed("CERTFR-2026-AVI-1547", "CERTFR-2026-AVI-1602"),
                f"{BASE}/CERTFR-2026-AVI-1547/json/": WITH_CVES,
            },
        )
        pipeline.run_source(conn, AVIS)

        assert calls == [AVIS.feed_url, f"{BASE}/CERTFR-2026-AVI-1547/json/"]
        assert cves_of(conn, "CERTFR-2026-AVI-1547") == EXPECTED

    def test_hicbir_detay_cekilemezse_hata(self, conn, monkeypatch):
        fake_network(
            monkeypatch,
            {
                AVIS.feed_url: feed("CERTFR-2026-AVI-1547"),
                f"{BASE}/CERTFR-2026-AVI-1547/json/": FetchError("HTTP 503"),
            },
        )

        with pytest.raises(FetchError, match="hiçbiri çekilemedi"):
            pipeline.run_source(conn, AVIS)
        # Feed'deki advisory yine de kaydedildi; çalıştırma hatayla kapandı.
        assert conn.execute("SELECT COUNT(*) FROM advisories").fetchone()[0] == 1
        assert conn.execute("SELECT status FROM crawl_runs").fetchone()[0] == "error"

    def test_yapi_degisirse_parse_error(self, conn, monkeypatch):
        fake_network(
            monkeypatch,
            {
                AVIS.feed_url: feed("CERTFR-2026-AVI-1547"),
                f"{BASE}/CERTFR-2026-AVI-1547/json/": '{"reference": "yeni biçim"}',
            },
        )

        with pytest.raises(ParseError):
            pipeline.run_source(conn, AVIS)

    def test_tek_calistirmada_ust_sinir(self, conn, monkeypatch):
        refs = [f"CERTFR-2026-AVI-{i:04d}" for i in range(pipeline.MAX_DETAIL_FETCHES + 5)]
        responses: dict[str, str | Exception] = {AVIS.feed_url: feed(*refs)}
        responses.update({f"{BASE}/{r}/json/": NO_CVES for r in refs})
        calls = fake_network(monkeypatch, responses)

        pipeline.run_source(conn, AVIS)

        assert len(calls) == 1 + pipeline.MAX_DETAIL_FETCHES
        pending = conn.execute(
            "SELECT COUNT(*) FROM advisories WHERE cves_checked_at IS NULL"
        ).fetchone()[0]
        assert pending == 5  # bir sonraki çalıştırmada alınır

    def test_detay_adimi_olmayan_kaynak_etkilenmez(self, conn, monkeypatch, cisa_feed_xml):
        calls = fake_network(monkeypatch, {sources.BY_SLUG["cisa"].feed_url: cisa_feed_xml})

        pipeline.run_source(conn, sources.BY_SLUG["cisa"])

        assert calls == [sources.BY_SLUG["cisa"].feed_url]
