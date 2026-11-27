# AdvCrawler — web arayüzü

Next.js 16 (App Router, TypeScript, Tailwind CSS 4, shadcn/ui + Base UI, TanStack Query, Zustand,
React Hook Form + Zod). Veriyi `crawler/api.py` (FastAPI) sağlar; tarayıcı yalnızca `/api/*`
görür, Next.js bu istekleri API'ye yönlendirir (`next.config.ts`).

## Çalıştırma

İki süreç gerekir (depo kökünden ve `web/` içinden):

```bash
uv run --group web uvicorn crawler.api:app --host 127.0.0.1 --port 8000   # kök dizin
npm run dev -- --hostname 127.0.0.1                                        # web/
```

Arayüz: http://127.0.0.1:3000. API başka bir adresteyse `ADVCRAWLER_API_ORIGIN` ile verilir.

## Ekranlar

| Yol | İçerik |
|---|---|
| `/` | Advisory listesi: arama, kaynak/tarih filtresi, sayfalama. Filtreler URL'de tutulur. |
| `/advisories/[id]` | Advisory detayı, CVE'ler ve özet. |
| `/cves`, `/cves/[cveId]` | CVE arama; CVE'nin geçtiği tüm advisory'ler. |
| `/health` | Kaynak başına son çalıştırmalar; 30 sn'de bir tazelenir. |

## Kontroller

```bash
npm run lint
npx tsc --noEmit      # önce bir kez `npx next typegen` (rota tipleri)
npm run build
```

`AGENTS.md`, `next dev` tarafından yazılır; Next.js 16 API'leri için `node_modules/next/dist/docs/`
okunmalı.
