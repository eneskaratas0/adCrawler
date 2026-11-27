# AdvCrawler — web arayüzü

Next.js 16 (App Router, TypeScript, Tailwind CSS 4, shadcn/ui + Base UI, TanStack Query, Zustand,
React Hook Form + Zod). Veriyi `crawler/api.py` (FastAPI) sağlar; tarayıcı yalnızca `/api/*`
görür, Next.js bu istekleri API'ye yönlendirir (`next.config.ts`).

## Çalıştırma

İki süreç gerekir (depo kökünden ve `web/` içinden):

```bash
uv run --group web uvicorn crawler.api:app --host 127.0.0.1 --port 8000   # kök dizin
npm run dev                                                                # web/
```

Arayüz: **http://localhost:3000** — passkey girişi IP adresinde çalışmaz, `127.0.0.1` kullanmayın.
API başka bir adresteyse `ADVCRAWLER_API_ORIGIN` ile verilir. İlk anahtar için kökte
`uv run advcrawler-auth enroll` çalıştırıp yazdırdığı bağlantıyı açın.

## Ekranlar

| Yol | İçerik |
|---|---|
| `/` | Advisory listesi: arama, kaynak/tarih filtresi, sayfalama. Filtreler URL'de tutulur. |
| `/advisories/[id]` | Advisory detayı, CVE'ler ve özet. |
| `/cves`, `/cves/[cveId]` | CVE arama; CVE'nin geçtiği tüm advisory'ler. |
| `/health` | Kaynak başına son çalıştırmalar; 30 sn'de bir tazelenir. Girişliyken "Run all sources" ve kart başına "Run" ile crawl başlatılır, ilerleme canlı izlenir. |
| `/sign-in`, `/enroll`, `/settings/keys` | Passkey girişi, kayıt bağlantısıyla anahtar ekleme, anahtar yönetimi. |

## Kontroller

```bash
npm run lint
npx tsc --noEmit      # önce bir kez `npx next typegen` (rota tipleri)
npm run build
```

### Uçtan uca testler (Playwright)

```bash
npx playwright install chromium   # bir kez
npm run test:e2e                  # yerelde uv PATH'te değilse: E2E_UV="python -m uv" npm run test:e2e
```

`e2e/` altındaki testler kendi ortamını kurar: `tests/e2e_app.py` ile tohumlanmış geçici bir
veritabanı, ağa çıkmayan sahte crawler'lı API (8100) ve ayrı klasöre (`.next-e2e`) derlenen
production build (3100). Passkey girişi Chromium'un sanal güvenlik anahtarıyla, kayıt bağlantısı
gerçek `advcrawler-auth enroll` ile alınır. Testler veritabanını paylaştığı için sırayla
çalışır; dosya numaraları sırayı belirler (tarama → giriş → crawl). Her test konsol hatası ya da
hydration uyuşmazlığında başarısız olur. Hata durumunda rapor: `npx playwright show-report`.

`AGENTS.md`, `next dev` tarafından yazılır; Next.js 16 API'leri için `node_modules/next/dist/docs/`
okunmalı.
