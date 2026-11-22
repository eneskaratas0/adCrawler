"""Kaynağa ait olmayan link'lerin reddedilmesi (bir feed başka kaynağın advisory'sini kapatamaz)."""

from urllib.parse import urlparse

import pytest

from crawler import db, pipeline, sources
from crawler.errors import ParseError


def rss_feed(*links: str) -> str:
    items = "".join(
        f"<item><title>Advisory {i}</title><link>{link}</link>"
        f"<description>CVE-2026-000{i}</description></item>"
        for i, link in enumerate(links)
    )
    return f'<?xml version="1.0"?><rss version="2.0"><channel>{items}</channel></rss>'


CERT_EU = sources.BY_SLUG["cert-eu"]
OWN = "https://cert.europa.eu/publications/security-advisories/2026-001/"
FOREIGN = "https://www.cisa.gov/news-events/ics-advisories/icsa-26-300-01"


class TestOwnsLink:
    @pytest.mark.parametrize(
        "link",
        [
            OWN,
            "http://cert.europa.eu/x",
            "https://CERT.EUROPA.EU/x",  # host büyük/küçük harf duyarsız
        ],
    )
    def test_kendi_host_u_kabul_edilir(self, link):
        assert CERT_EU.owns_link(link)

    @pytest.mark.parametrize(
        "link",
        [
            FOREIGN,
            "https://cert.europa.eu.evil.example/x",  # sonek benzerliği yetmez
            "https://evil.example/cert.europa.eu",
            "https://evil.example@x.cert.europa.eu/",  # alt alan adı izinli değil
            "javascript://cert.europa.eu/%0aalert(1)",
            "ftp://cert.europa.eu/x",
            "/relative/path",
        ],
    )
    def test_yabanci_veya_gecersiz_link_reddedilir(self, link):
        assert not CERT_EU.owns_link(link)

    @pytest.mark.parametrize("source", sources.SOURCES, ids=lambda s: s.slug)
    def test_her_kaynak_host_tanimlar(self, source):
        assert source.allowed_hosts
        assert all(h == h.lower() for h in source.allowed_hosts)

    def test_kaynaklar_arasinda_host_cakismasi_yok(self):
        """CERT-FR avis/alerte aynı siteyi paylaşır; diğer kaynaklar paylaşmamalı."""
        cert_fr = {"cert-fr-avis", "cert-fr-alerte"}
        for a in sources.SOURCES:
            for b in sources.SOURCES:
                if a.slug < b.slug and not {a.slug, b.slug} <= cert_fr:
                    assert not a.allowed_hosts & b.allowed_hosts, (a.slug, b.slug)

    def test_cisa_feed_url_host_u_izinli(self):
        cisa = sources.BY_SLUG["cisa"]
        assert urlparse(cisa.feed_url).hostname in cisa.allowed_hosts


class TestBuildRecords:
    def test_yabanci_link_atlanir(self, caplog):
        records = pipeline.build_records(CERT_EU, rss_feed(OWN, FOREIGN))

        assert [r["link"] for r in records] == [OWN]
        assert "kaynağa ait olmayan link atlandı" in caplog.text

    def test_hepsi_reddedilirse_parse_error(self):
        with pytest.raises(ParseError, match="izinli host"):
            pipeline.build_records(CERT_EU, rss_feed(FOREIGN))

    def test_cisa_fixture_tamamen_kabul_edilir(self, cisa_feed_xml):
        assert len(pipeline.build_records(sources.BY_SLUG["cisa"], cisa_feed_xml)) == 30


class TestKaynakGaspi:
    def test_ele_gecirilmis_feed_baska_kaynagin_linkini_kapatamaz(self, tmp_path, monkeypatch):
        conn = db.connect(tmp_path / "t.db")
        try:
            monkeypatch.setattr(pipeline, "fetch_text", lambda url: rss_feed(OWN, FOREIGN))
            pipeline.run_source(conn, CERT_EU)

            stored = {r[0] for r in conn.execute("SELECT link FROM advisories")}
            assert stored == {OWN}
        finally:
            conn.close()
