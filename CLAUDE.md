# AdvCrawler

## Amaç
Güvenlik danışmanlığı (advisory) raporlarını ulusal CERT'ler ve vendor PSIRT'lerinden toplayan bir crawler. Kayıtlar SQLite'a yazılır, advisory'lerde geçen CVE'ler çıkarılıp ilişkilendirilir.

## Teknoloji Yığını
- Python ≥3.11, bağımlılık yönetimi `uv`
- `httpx` (HTTP), `beautifulsoup4` (yalnızca CISA HTML scraper'ı için)
- Kalıcılık: stdlib `sqlite3` — **ORM kullanılmıyor**
- RSS/RDF ayrıştırma: stdlib `xml.etree` — `feedparser` bağımlılığı bilinçli olarak eklenmedi
- Test: `pytest`, lint: `ruff` (satır uzunluğu 100)

## Mimari
Akış: `cli.py` → `pipeline.run_source()` → `http_client.fetch_text()` → `rss.parse_feed()` → kategori/CVE türetme → `db` upsert → `crawl_runs` kaydı.

- **Yeni kaynak eklemek** = `crawler/sources.py`'a bir `Source` satırı. `allowed_hosts` zorunludur: advisory link'lerinin gerçekte bulunduğu host'lar (tam eşleşme; feed URL'inin host'u ile aynı olmayabilir). Başka host'taki link'ler atlanır, hepsi atlanırsa `ParseError` — bir feed başka kaynağın link'lerini sahiplenemez. Kaynağa özgü davranış gerekiyorsa `derive_category` fonksiyonu verilir (bkz. `cisa.derive_category`). Feed CVE vermiyorsa `detail_cves` (bkz. `cert_fr.py` JSON, `jvn.py` HTML): her advisory'nin detay belgesi bir kez çekilir (`cves_checked_at`); ayrıştırıcı saf kalır, çekmeyi pipeline yapar. Detayda CVE olmaması hata değildir, belgenin yapısının değişmesi `ParseError`'dır.
- **Kaynak modülleri saf olmalı** — `cisa.py` yalnızca CISA'ya özgü ayrıştırma içerir; fetch/persist/CLI sorumluluğu almaz.
- **Tekilleştirme anahtarı `link`** (UNIQUE). Upsert'te `first_seen` korunur, `last_seen` güncellenir.
- **Web API** (`api.py`) yalnızca HTTP katmanıdır; SQL `queries.py`'da durur. İstekler `db.connect_reader()` (salt-okunur) kullanır, şema/migrasyon yalnızca açılışta `db.connect()` ile yapılır.
- **Web arayüzü** (`web/`, Next.js 16): veriyi yalnızca `/api/*` üzerinden alır (Next.js FastAPI'ye yönlendirir). Yanıt şemaları `web/src/lib/api.ts`'deki Zod şemalarıdır; `queries.py`'ın döndürdüğü alanlar değişirse orası da güncellenir. Next.js 16 API'leri eğitim verisinden farklı: kod yazmadan önce `web/node_modules/next/dist/docs/` okunur.
- **Passkey girişi** (`auth.py` + `auth_store.py`): yazma/yönetim uç noktaları `require_session` bağımlılığıyla korunur, durum değiştiren her istek `Origin` kontrolünden geçer. Belirteçler veritabanına yalnızca SHA-256 özeti olarak yazılır. `auth_store.py` ve `auth_cli.py` stdlib dışında bağımlılık almaz (kurtarma CLI'ı web grubu olmadan çalışmalı; test bunu denetler). Arayüzde gezinme bağlantıları `ButtonLink` ile yazılır, Base UI `Button render={<Link/>}` ile değil (role="button" ekliyor).
- **Web'den crawl** (`crawl_jobs.py`): `POST /api/crawls` `require_session` + Origin ister. Aynı anda tek iş, kaynaklar sırayla; cron çakışması `db.start_run` kilidiyle çözülür (kaynak "skipped"). `run_source` beklenmeyen hatada da çalıştırmayı `error` olarak kapatır — uzun yaşayan API sürecinde kaynak 30 dk kilitli kalmasın.
- **Şema değişikliği** `schema.sql` + `migrations.py`'a birlikte yazılır: yeni DB `schema.sql`'den kurulur, mevcut DB `PRAGMA user_version` migrasyonuyla yükseltilir. `MIGRATIONS` listesine yalnızca **sona** ekleme yapılır.

## Konvansiyonlar
- Kod içi yorumlar, log mesajları ve docstring'ler Türkçe.
- Beklenen hatalar `CrawlerError` alt tiplerine (`FetchError`, `ParseError`, `StorageError`) sarılır; beklenmeyenler traceback vermeli.
- **Boş sonuç hatadır.** Feed/sayfa parse edilip 0 kayıt çıkıyorsa `ParseError` fırlatılır — sessiz veri kaybı, "yeni advisory yok" gibi görünen en tehlikeli hata.
- Çıkış kodu: başarı 0, hata 1 (cron/CI yakalayabilsin). `--all`'da bir kaynağın hatası diğerlerini durdurmaz.
- Testler ağ erişimi gerektirmez; `tests/fixtures/` altındaki gerçek feed/HTML snapshot'ları kullanılır. Uçtan uca testler (`web/e2e/`) de ağa çıkmaz: `tests/e2e_app.py` tohum verisi ve sahte crawler sağlar; tohum değişirse `web/e2e/env.ts` içindeki `SEED` da güncellenir. Yeni ekran ya da akış eklenince `web/e2e/`'ye test eklenir.

## Komutlar
```bash
uv run advcrawler --all              # tüm kaynakları çalıştır
uv run advcrawler --source cisa      # tek kaynak
uv run advcrawler --list-sources
uv run --group dev pytest
uv run --group dev ruff check .
uv run --group web uvicorn crawler.api:app --host 127.0.0.1 --port 8000   # web API
cd web && npm run dev                                                     # web arayüzü (http://localhost:3000)
uv run advcrawler-auth enroll                                             # passkey kayıt bağlantısı
cd web && npm run test:e2e                                                # uçtan uca testler (yerelde: E2E_UV="python -m uv")
```

## Geliştirme Süreci
Geliştirme adımları kullanıcı tarafından sırayla bildirilir. Yol haritası ve bilinen eksikler için `docs/sources.md` ve README'lerin backlog bölümlerine bakılır.
