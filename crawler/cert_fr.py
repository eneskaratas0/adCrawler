"""CERT-FR (ANSSI): advisory detaylarından CVE çıkarma.

CERT-FR feed'leri CVE vermiyor (avis feed'inde 40 kaydın 2'sinde geçiyor); CVE'ler her
advisory'nin kendi sayfasında. Sayfanın HTML'ini kazımak yerine CERT-FR'ın her advisory için
yayınladığı JSON'u kullanıyoruz (`<link>/json/`): yapılandırılmış, `cves` listesi doğrudan
var ve sayfadaki cve.org bağlantılarıyla birebir aynı (avis 1547/1602/1603/1604 ile denendi).

Saf modül: çekme işi pipeline'da. Yalnızca URL üretir ve yanıtı ayrıştırır.
"""

import json

from crawler.cve import CVE_RE
from crawler.errors import ParseError


def detail_json_url(link: str) -> str:
    """'https://.../avis/CERTFR-2026-AVI-1547/' -> '.../avis/CERTFR-2026-AVI-1547/json/'."""
    return link.rstrip("/") + "/json/"


def parse_detail_cves(text: str) -> list[str]:
    """Advisory JSON'undan CVE kimlikleri (tekil, sıralı). CVE'siz advisory boş liste döner.

    `cves` alanı yoksa ya da beklenen biçimde değilse `ParseError`: CERT-FR JSON yapısını
    değiştirmiş demektir — sessizce "CVE yok" saymak tam da kaçınılan hata olurdu.
    """
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ParseError(f"CERT-FR advisory JSON'u ayrıştırılamadı: {exc}") from exc
    cves = data.get("cves") if isinstance(data, dict) else None
    if not isinstance(cves, list):
        raise ParseError("CERT-FR advisory JSON'unda 'cves' listesi yok — yapı değişmiş olabilir.")
    names = {
        entry["name"].strip().upper()
        for entry in cves
        if isinstance(entry, dict) and isinstance(entry.get("name"), str)
    }
    return sorted(n for n in names if CVE_RE.fullmatch(n))
