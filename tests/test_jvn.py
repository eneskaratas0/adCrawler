from pathlib import Path

import pytest

from crawler import db, jvn, pipeline, sources
from crawler.errors import ParseError

FIXTURES = Path(__file__).parent / "fixtures"
JVN = sources.BY_SLUG["jvn"]

# Gerçek JVN sayfaları (2026-11-27):
# - JVN#36592422: CVE cve.org bağlantısı olarak verilmiş.
# - JVN#89009783: CVE'ler yalnızca düz metin; sayfada hiç cve.org bağlantısı yok.
# - JVNVU#91615135: iki CVE, hem metinde hem "Other Information" tablosunda bağlantı olarak.
LINKED = (FIXTURES / "jvn_linked_cve.html").read_text(encoding="utf-8")
PLAIN = (FIXTURES / "jvn_plain_cves.html").read_text(encoding="utf-8")
VU = (FIXTURES / "jvnvu_cves.html").read_text(encoding="utf-8")

LINK = "https://jvn.jp/en/jp/JVN36592422/"


def page(body: str, heading: str = "JVN#12345678<br />Bir ürün") -> str:
    return (
        "<html><body><div id='wrapper'><div id='leftarea'>"
        f"<h1 class='h1ver2'>{heading}</h1>{body}</div>"
        "<div id='rightarea'>Menü: CVE-2020-0001</div></div></body></html>"
    )


class TestParse:
    def test_detay_adresi_linkin_kendisi(self):
        assert jvn.detail_url(LINK) == LINK

    def test_baglantili_cve(self):
        assert jvn.parse_detail_cves(LINKED) == ["CVE-2026-105831"]

    def test_yalnizca_duz_metin_cveler(self):
        assert jvn.parse_detail_cves(PLAIN) == [
            "CVE-2026-113362",
            "CVE-2026-113363",
            "CVE-2026-113364",
        ]

    def test_jvnvu_sayfasi_tekrarlar_tekillesir(self):
        assert jvn.parse_detail_cves(VU) == ["CVE-2025-46267", "CVE-2025-53472"]

    def test_cvesiz_advisory_bos_liste(self):
        # Boş sonuç burada hata değil: CVE'si henüz atanmamış advisory'ler olabiliyor.
        assert jvn.parse_detail_cves(page("<p>CVE atanmadı.</p>")) == []

    def test_govde_disindaki_cveler_alinmaz(self):
        text = page("<div class='textbox'><p>cve-2026-1111 ve CVE-2026-1111</p></div>")
        assert jvn.parse_detail_cves(text) == ["CVE-2026-1111"]

    def test_script_icindeki_metin_alinmaz(self):
        text = page("<script>var x = 'CVE-2026-2222';</script><p>CVE-2026-3333</p>")
        assert jvn.parse_detail_cves(text) == ["CVE-2026-3333"]

    @pytest.mark.parametrize(
        "text",
        [
            "<html><body>Bakım çalışması</body></html>",
            # Gövde var ama başlıkta JVN kimliği yok: başka bir sayfa dönmüş.
            page("<p>CVE-2026-1234</p>", heading="Not Found"),
        ],
    )
    def test_beklenmeyen_yapi_parse_error(self, text):
        with pytest.raises(ParseError):
            jvn.parse_detail_cves(text)


def feed(*links: str) -> str:
    """JVN biçiminde (RSS 1.0/RDF), özetinde CVE olmayan küçük bir feed."""
    items = "".join(
        f'<item rdf:about="{link}"><title>Bir zafiyet</title><link>{link}</link>'
        f"<description>Yalnızca JVN kimliği.</description>"
        f"<dc:date>2026-11-27T12:00:00+09:00</dc:date></item>"
        for link in links
    )
    return (
        '<?xml version="1.0"?><rdf:RDF xmlns="http://purl.org/rss/1.0/" '
        'xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" '
        f'xmlns:dc="http://purl.org/dc/elements/1.1/"><channel/>{items}</rdf:RDF>'
    )


@pytest.fixture
def conn(tmp_path):
    connection = db.connect(tmp_path / "t.db")
    yield connection
    connection.close()


class TestPipeline:
    def test_detay_sayfasindan_cveler_baglanir(self, conn, monkeypatch):
        plain_link = "https://jvn.jp/en/jp/JVN89009783/"
        responses = {JVN.feed_url: feed(LINK, plain_link), LINK: LINKED, plain_link: PLAIN}
        calls: list[str] = []

        def fetch(url):
            calls.append(url)
            return responses[url]

        monkeypatch.setattr(pipeline, "fetch_text", fetch)

        new_count, cve_links = pipeline.run_source(conn, JVN)

        assert new_count == 2
        assert cve_links == 4
        assert sorted(calls) == sorted([JVN.feed_url, LINK, plain_link])
        assert conn.execute("SELECT status FROM crawl_runs").fetchone()[0] == "success"

    def test_yapi_degisirse_parse_error(self, conn, monkeypatch):
        responses = {JVN.feed_url: feed(LINK), LINK: "<html>yeni tasarım</html>"}
        monkeypatch.setattr(pipeline, "fetch_text", lambda url: responses[url])

        with pytest.raises(ParseError):
            pipeline.run_source(conn, JVN)
        assert conn.execute("SELECT status FROM crawl_runs").fetchone()[0] == "error"
