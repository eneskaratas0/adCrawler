# AdvCrawler

*[English](README.en.md)*

Güvenlik danışmanlığı (advisory) raporlarını ulusal CERT'ler ve vendor PSIRT'lerinden toplayan bir crawler. Kayıtlar SQLite'a yazılır, advisory'lerde geçen CVE'ler çıkarılıp ilişkilendirilir.

## Kaynaklar

7 kaynak RSS/RDF üzerinden takip ediliyor:

| Slug | Kaynak |
|---|---|
| `cisa` | CISA (ABD) — Alert, ICS Advisory, Cybersecurity Advisory |
| `cert-eu` | CERT-EU (AB) |
| `cert-fr-avis` / `cert-fr-alerte` | CERT-FR / ANSSI (Fransa) |
| `jvn` | JVN / JPCERT/CC (Japonya) |
| `msrc` | Microsoft MSRC |
| `cisco` | Cisco PSIRT |

Yeni kaynak eklemek [`crawler/sources.py`](crawler/sources.py)'a bir satır eklemektir; satırda advisory link'lerinin bulunduğu host'lar (`allowed_hosts`) belirtilir, başka host'a işaret eden item'lar atlanır. Kaynak araştırması: [`docs/sources.md`](docs/sources.md).

## Kurulum

Bağımlılık yönetimi [`uv`](https://docs.astral.sh/uv/) ile yapılıyor.

```bash
uv sync
```

## Kullanım

```bash
uv run advcrawler --list-sources     # kaynakları listele
uv run advcrawler --source cisa      # tek kaynak
uv run advcrawler --all              # tüm kaynaklar
```

Veri `data/advisories.db` (SQLite) dosyasına yazılır, git'e dahil edilmez. Başarılı çalıştırma 0, hata durumunda 1 çıkış kodu döner — zamanlanmış çalıştırmada (cron/CI) hata bu şekilde yakalanır. `--all` çalışırken bir kaynağın hatası diğerlerini durdurmaz.

İsteğe bağlı: `ADVCRAWLER_CONTACT` tanımlıysa User-Agent'a iletişim adresi eklenir.

## Web API

Web arayüzünün okuduğu salt-okunur JSON API (FastAPI). Yalnızca bu makineden erişilebilir:

```bash
uv run --group web uvicorn crawler.api:app --host 127.0.0.1 --port 8000
```

| Uç nokta | Açıklama |
|---|---|
| `GET /api/advisories?q=&source=&category=&from=&to=&sort=&limit=&offset=` | Liste + tam metin arama. `from`/`to` kaynağın bildirdiği gün (YYYY-MM-DD, uçlar dahil); `sort` = `newest` (varsayılan) veya `relevance`; `limit` en fazla 100. |
| `GET /api/advisories/{id}` | Tek advisory, özet ve CVE'leriyle. |
| `GET /api/cves/{cve_id}` | CVE'nin geçtiği advisory'ler (büyük/küçük harf duyarsız). |
| `GET /api/sources/health` | Her kaynağın son çalıştırmaları, son başarı zamanı, ardışık hata sayısı. |
| `POST /api/crawls` `{"source": "cisa"}` | Crawl'u arka planda başlatır (gövde boşsa tüm kaynaklar). **Oturum ve Origin gerekir.** Sürmekte olan iş varsa 409. |
| `GET /api/crawls/current`, `GET /api/crawls/{id}` | İşin kaynak bazında ilerlemesi (bekliyor / çalışıyor / başarılı / hata / atlandı). |

Etkileşimli belge: `http://127.0.0.1:8000/docs`. Bu API'yi kullanan Next.js arayüzü `web/` altındadır; çalıştırma için [web/README.md](web/README.md). Veritabanı yolu `ADVCRAWLER_DB` ile değiştirilebilir. Veri uç noktaları veritabanına yazamaz (`PRAGMA query_only`).

### Passkey girişi

Okuma herkese açık (yalnızca bu makine); anahtar yönetimi ve crawl başlatma passkey/güvenlik anahtarıyla giriş ister. Web'den başlatılan crawl'lar arka planda, aynı anda tek iş olarak ve kaynaklar sırayla çalışır; cron ile aynı kaynak çakışırsa o kaynak atlanır. Tek kullanıcı, tek faktör (sahiplik).

```bash
uv run advcrawler-auth enroll        # tek kullanımlık kayıt bağlantısı (15 dk) — ilk anahtar ve kayıp anahtar kurtarma
uv run advcrawler-auth list          # kayıtlı anahtarlar
uv run advcrawler-auth revoke 3      # anahtarı sil (o anahtarla açılmış oturumlar da biter)
uv run advcrawler-auth sign-out-all  # tüm oturumları kapat
```

- Passkey'ler alan adına bağlıdır: arayüzü **http://localhost:3000** adresinden açın (`127.0.0.1` ile çalışmaz).
- Oturum çerezi HttpOnly + SameSite=Strict, 12 saat geçerli; veritabanında yalnızca belirtecin SHA-256 özeti saklanır. Durum değiştiren her istekte `Origin` başlığı doğrulanır.
- Sunucuya geçişte `ADVCRAWLER_RP_ID` (alan adı) ve `ADVCRAWLER_ORIGIN` (`https://...`) ayarlanır; HTTPS'te çerezler `Secure` olur. Alan adı değişince anahtarlar yeniden kaydedilir.
- Uç noktalar: `GET /api/auth/session`, `POST /api/auth/{register,login}/{options,verify}`, `POST /api/auth/logout`, `GET /api/auth/credentials`, `DELETE /api/auth/credentials/{id}`.

## Şema

| Tablo | Amaç |
|---|---|
| `sources` | Kaynaklar (`cisa`, `cert-eu`, …) |
| `advisories` | Advisory kayıtları; `link` benzersiz (tekilleştirme anahtarı), `first_seen`/`last_seen` izlenir; `cves_checked_at`: CVE'leri detay belgesinden alınan kaynaklarda (CERT-FR) denetim zamanı |
| `cves` + `advisory_cves` | Advisory başlık ve özetlerinden çıkarılan CVE'ler (çoka-çok) |
| `crawl_runs` | Her çalıştırmanın kaydı: durum, yeni kayıt sayısı, hata mesajı |
| `advisories_fts` | Başlık + özet üzerinde FTS5 tam metin indeksi; tetikleyicilerle senkron, aksan duyarsız |
| `passkey_credentials` | Web arayüzü girişi için passkey (WebAuthn) açık anahtarları |

Tam DDL: [`crawler/schema.sql`](crawler/schema.sql). Şema değişiklikleri `PRAGMA user_version` tabanlı migrasyonlarla uygulanır ([`crawler/migrations.py`](crawler/migrations.py)) — mevcut veritabanları otomatik yükseltilir.

Veritabanı WAL modunda açılır: cron ve web API aynı dosyayı birbirini bloklamadan kullanır. Bir kaynak için aynı anda tek çalıştırmaya izin verilir; ikincisi `CrawlInProgressError` ile atlanır. 30 dakikadan uzun süren `running` kayıtları yarım kalmış sayılır.

## Yol Haritası

Sıradaki işler, öncelik sırasıyla:

- **Tarihsel backfill** — CISA'nın HTML listesi 506 sayfa (~5060 advisory) ile RSS'in kapsamadığı arşivi taşıyor. Önkoşul: istekler arası gecikme, kaldığı yerden devam, ilerleme takibi.
- **Conditional GET** (ETag / If-Modified-Since) — her çalıştırmada tam indirmeyi önler; MSRC feed'i ~4500 item olduğu için belirgin kazanç.
- **Retry/backoff** — geçici ağ hataları şu an tüm kaynağı düşürüyor.
- **CISA KEV (JSON/CSV) ve ICS CSAF 2.0** — RSS'ten çok daha zengin, resmî makine-okunur kaynaklar.
- **USOM / Siber Güvenlik Başkanlığı** — SPA olduğu için headless browser gerekiyor.
- Vendor listesinin genişletilmesi (Fortinet, Palo Alto, VMware, Oracle, Adobe …).

Ayrıntı ve açık sorular: [`docs/sources.md`](docs/sources.md).

## Geliştirme

```bash
uv run --group dev pytest      # testler (ağ erişimi gerekmez, fixture'larla çalışır)
uv run --group dev ruff check .
cd web && npm run test:e2e    # uçtan uca tarayıcı testleri (bkz. web/README.md)
```

## Yapı

```
crawler/
  cli.py           # komut satırı arayüzü
  pipeline.py      # kaynak çalıştırma akışı (fetch -> parse -> türet -> yaz)
  sources.py       # kaynak tanımları
  rss.py           # RSS 2.0 / RDF ayrıştırma (namespace'ten bağımsız)
  cve.py           # CVE kimliği çıkarma
  cisa.py          # CISA'ya özgü: kategori türetme + HTML scraper (backfill için)
  db.py            # SQLite kalıcılık
  queries.py       # web API'nin salt-okunur sorguları
  api.py           # FastAPI uygulaması (web arayüzü için)
  auth.py          # passkey (WebAuthn) girişi
  auth_store.py    # anahtar, oturum ve kayıt belirteci kalıcılığı
  auth_cli.py      # advcrawler-auth (kayıt bağlantısı, kurtarma)
  crawl_jobs.py    # web'den başlatılan crawl işleri (arka plan, tek iş)
  migrations.py    # şema migrasyonları
  schema.sql       # tablo tanımları
  http_client.py   # ortak HTTP client (User-Agent)
  errors.py        # CrawlerError hiyerarşisi
tests/             # fixture'lar gerçek feed/HTML snapshot'ları
data/              # SQLite dosyası (git'e dahil değil)
docs/sources.md    # kaynak araştırması
web/               # Next.js arayüzü (web/README.md)
```
