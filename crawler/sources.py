"""Kaynak tanımları.

`docs/sources.md`'de araştırılan kaynakların hepsi RSS yayınlıyor, bu yüzden yeni kaynak
eklemek buraya bir satır eklemek demek — kod yazmak değil. Kaynağa özgü davranış gerekirse
`derive_category` ile verilir.
"""

from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urlparse

from crawler import cert_fr, cisa, jvn


@dataclass(frozen=True)
class DetailCves:
    """Feed'i CVE vermeyen kaynaklar için: advisory başına bir detay belgesinden CVE alma.

    `url` advisory link'inden çekilecek adresi, `parse` yanıttan CVE listesini üretir (saf).
    Çekme pipeline'dadır; her advisory bir kez denetlenir (`advisories.cves_checked_at`).
    """

    url: Callable[[str], str]
    parse: Callable[[str], list[str]]


CERT_FR_DETAIL_CVES = DetailCves(url=cert_fr.detail_json_url, parse=cert_fr.parse_detail_cves)
JVN_DETAIL_CVES = DetailCves(url=jvn.detail_url, parse=jvn.parse_detail_cves)


@dataclass(frozen=True)
class Source:
    slug: str
    name: str
    feed_url: str
    # Advisory link'lerinin bulunabileceği host'lar (tam eşleşme). Feed'deki item'lar başka bir
    # kaynağın URL'ini taşıyamaz: `link` global UNIQUE olduğu için ele geçirilmiş bir feed,
    # başka kaynağın gelecekteki advisory'lerini önceden sahte içerikle kapatabilirdi.
    allowed_hosts: frozenset[str]
    # Advisory URL'inden (kategori, advisory_kodu) türetir. Yoksa ikisi de None kalır.
    derive_category: Callable[[str], tuple[str | None, str | None]] | None = None
    # Feed CVE vermiyorsa: her yeni advisory'nin detayından CVE al (bkz. DetailCves).
    detail_cves: DetailCves | None = None

    def owns_link(self, link: str) -> bool:
        """Link http(s) ve host'u bu kaynağa ait mi?"""
        parsed = urlparse(link)
        return parsed.scheme in ("http", "https") and parsed.hostname in self.allowed_hosts


SOURCES = [
    Source(
        slug=cisa.SOURCE_SLUG,
        name=cisa.SOURCE_NAME,
        feed_url=cisa.FEED_URL,
        allowed_hosts=frozenset({"www.cisa.gov"}),
        derive_category=cisa.derive_category,
    ),
    Source(
        slug="cert-eu",
        name="CERT-EU (AB)",
        feed_url="https://cert.europa.eu/publications/security-advisories-rss",
        allowed_hosts=frozenset({"cert.europa.eu"}),
    ),
    Source(
        slug="cert-fr-avis",
        name="CERT-FR / ANSSI — Avis",
        feed_url="https://www.cert.ssi.gouv.fr/avis/feed/",
        # Feed eski alan adında, link'ler yenisinde (cert.cyber.gouv.fr).
        allowed_hosts=frozenset({"www.cert.ssi.gouv.fr", "www.cert.cyber.gouv.fr"}),
        # Feed özetlerinde CVE yok; her advisory'nin JSON'unda var.
        detail_cves=CERT_FR_DETAIL_CVES,
    ),
    Source(
        slug="cert-fr-alerte",
        name="CERT-FR / ANSSI — Alerte",
        feed_url="https://www.cert.ssi.gouv.fr/alerte/feed/",
        allowed_hosts=frozenset({"www.cert.ssi.gouv.fr", "www.cert.cyber.gouv.fr"}),
        detail_cves=CERT_FR_DETAIL_CVES,
    ),
    Source(
        slug="jvn",
        name="JVN / JPCERT/CC (Japonya)",
        # RSS 1.0/RDF formatında. /en/rss/ (sondaki slash) HTML sayfası döndürür.
        feed_url="https://jvn.jp/en/rss/jvn.rdf",
        allowed_hosts=frozenset({"jvn.jp"}),
        # Feed JVN# kimliği veriyor, CVE vermiyor; CVE'ler advisory sayfasında.
        detail_cves=JVN_DETAIL_CVES,
    ),
    Source(
        slug="msrc",
        name="Microsoft MSRC",
        feed_url="https://api.msrc.microsoft.com/update-guide/rss",
        allowed_hosts=frozenset({"msrc.microsoft.com"}),
    ),
    Source(
        slug="cisco",
        name="Cisco PSIRT",
        # rss.x?i=44 artık HTML sayfası döndürüyor; gerçek feed bu adreste.
        feed_url="https://sec.cloudapps.cisco.com/security/center/psirtrss20/CiscoSecurityAdvisory.xml",
        allowed_hosts=frozenset({"sec.cloudapps.cisco.com"}),
    ),
]

BY_SLUG = {source.slug: source for source in SOURCES}
