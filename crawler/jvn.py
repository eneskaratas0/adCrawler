"""JVN (JPCERT/CC): advisory detay sayfalarından CVE çıkarma.

JVN feed'i CVE vermiyor (JVN# kimlikleri kullanıyor); CVE'ler her advisory'nin kendi
sayfasında. JVN yapılandırılmış bir belge (JSON/CSAF) yayınlamıyor, bu yüzden sayfanın HTML'i
okunur. CVE'ler sayfada tutarsız biçimde geçiyor: çoğunda cve.org bağlantısı, bazılarında
yalnızca düz metin (ör. JVN#89009783). Bu yüzden bağlantılara değil, advisory gövdesinin
(`div#leftarea`) metnine bakılır; sağ menü ve sayfa iskeleti dışarıda kalır.

Saf modül: çekme işi pipeline'da. Yalnızca URL üretir ve yanıtı ayrıştırır. BeautifulSoup
yalnızca CISA kazıyıcısı için olduğundan burada stdlib `html.parser` kullanılır.
"""

import re
from html.parser import HTMLParser

from crawler.cve import extract_cves
from crawler.errors import ParseError

# JVN#12345678, JVNVU#12345678, JVNTA#12345678 ...
ADVISORY_ID_RE = re.compile(r"JVN[A-Z]*#\d+")


def detail_url(link: str) -> str:
    """Advisory'nin detayı link'in kendisi (ör. 'https://jvn.jp/en/jp/JVN36592422/')."""
    return link


class _BodyText(HTMLParser):
    """`div#leftarea` içindeki metni ve oradaki `h1` başlığını toplar."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.found = False
        self.depth = 0  # leftarea içindeyken açık div sayısı (leftarea'nın kendisi dahil)
        self.in_h1 = False
        self.skip = 0  # script/style içindeyken metin alınmaz
        self.text: list[str] = []
        self.heading: list[str] = []

    def handle_starttag(self, tag, attrs):
        if self.depth:
            if tag == "div":
                self.depth += 1
            elif tag == "h1":
                self.in_h1 = True
            elif tag in ("script", "style"):
                self.skip += 1
        elif tag == "div" and dict(attrs).get("id") == "leftarea":
            self.found = True
            self.depth = 1

    def handle_endtag(self, tag):
        if not self.depth:
            return
        if tag == "div":
            self.depth -= 1
        elif tag == "h1":
            self.in_h1 = False
        elif tag in ("script", "style") and self.skip:
            self.skip -= 1

    def handle_data(self, data):
        if self.depth and not self.skip:
            self.text.append(data)
            if self.in_h1:
                self.heading.append(data)


def parse_detail_cves(text: str) -> list[str]:
    """Advisory sayfasından CVE kimlikleri (tekil, sıralı). CVE'siz advisory boş liste döner.

    Advisory gövdesi ya da başlıktaki JVN kimliği bulunamazsa `ParseError`: JVN sayfa yapısını
    değiştirmiş (ya da bir bakım/hata sayfası dönmüş) demektir — sessizce "CVE yok" saymak
    tam da kaçınılan hata olurdu.
    """
    parser = _BodyText()
    parser.feed(text)
    parser.close()
    if not parser.found:
        raise ParseError(
            "JVN sayfasında advisory gövdesi (div#leftarea) yok — yapı değişmiş olabilir."
        )
    if not ADVISORY_ID_RE.search(" ".join(parser.heading)):
        raise ParseError("JVN sayfasının başlığında JVN kimliği yok — yapı değişmiş olabilir.")
    return sorted(extract_cves(" ".join(parser.text)))
