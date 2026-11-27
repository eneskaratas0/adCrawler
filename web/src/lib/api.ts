// FastAPI (crawler/api.py) sözleşmesi. Şemalar crawler/queries.py'ın döndürdüğü dict'lerle
// birebir aynı olmalı; yanıt Zod ile doğrulanır, böylece API değişirse hata burada, açık bir
// mesajla çıkar — ekranda sessizce "undefined" görünmez.
import { queryOptions } from "@tanstack/react-query";
import { z } from "zod";

export const PAGE_SIZE = 50;

const SourceRef = z.object({ slug: z.string(), name: z.string() });

export const Advisory = z.object({
  id: z.number(),
  title: z.string(),
  link: z.string(),
  published_at: z.string().nullable(),
  category: z.string().nullable(),
  advisory_code: z.string().nullable(),
  first_seen: z.string(),
  last_seen: z.string(),
  source: SourceRef,
  cves: z.array(z.string()),
});
export type Advisory = z.infer<typeof Advisory>;

const AdvisoryDetail = Advisory.extend({ summary: z.string().nullable() });
export type AdvisoryDetail = z.infer<typeof AdvisoryDetail>;

const AdvisoryPage = z.object({
  items: z.array(Advisory),
  total: z.number(),
  limit: z.number(),
  offset: z.number(),
});
export type AdvisoryPage = z.infer<typeof AdvisoryPage>;

const CveResult = z.object({ cve_id: z.string(), advisories: z.array(Advisory) });

export const RunStatus = z.enum(["running", "success", "error", "interrupted"]);
export type RunStatus = z.infer<typeof RunStatus>;

const Run = z.object({
  id: z.number(),
  status: RunStatus,
  started_at: z.string(),
  finished_at: z.string().nullable(),
  new_count: z.number().nullable(),
  error_message: z.string().nullable(),
});
export type Run = z.infer<typeof Run>;

const SourceHealth = z.object({
  slug: z.string(),
  name: z.string(),
  feed_url: z.string(),
  advisory_count: z.number(),
  last_run: Run.nullable(),
  last_success_at: z.string().nullable(),
  consecutive_failures: z.number(),
  recent_runs: z.array(Run),
});
export type SourceHealth = z.infer<typeof SourceHealth>;

/** HTTP durum kodunu taşıyan hata; ekranlar 404 ile "API'ye ulaşılamadı"yı ayırt eder. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function getJson<T>(path: string, schema: z.ZodType<T>): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, { headers: { Accept: "application/json" } });
  } catch {
    throw new ApiError(0, "The API could not be reached.");
  }
  if (!response.ok) {
    throw new ApiError(response.status, `${path} returned HTTP ${response.status}.`);
  }
  return schema.parse(await response.json());
}

export const CVE_PATTERN = /^CVE-\d{4}-\d{4,}$/;

/** crawler.queries.normalize_cve_id ile aynı kural. */
export function normalizeCveId(raw: string): string | null {
  const candidate = raw.trim().toUpperCase();
  return CVE_PATTERN.test(candidate) ? candidate : null;
}

export type AdvisoryFilters = {
  q: string;
  source: string;
  from: string;
  to: string;
  sort: "newest" | "relevance";
  page: number;
};

export function advisoriesQuery(filters: AdvisoryFilters) {
  const params = new URLSearchParams();
  if (filters.q) params.set("q", filters.q);
  if (filters.source) params.set("source", filters.source);
  if (filters.from) params.set("from", filters.from);
  if (filters.to) params.set("to", filters.to);
  if (filters.q && filters.sort === "relevance") params.set("sort", "relevance");
  params.set("limit", String(PAGE_SIZE));
  params.set("offset", String((filters.page - 1) * PAGE_SIZE));
  return queryOptions({
    queryKey: ["advisories", filters],
    queryFn: () => getJson(`/api/advisories?${params}`, AdvisoryPage),
  });
}

export function advisoryQuery(id: string) {
  return queryOptions({
    queryKey: ["advisory", id],
    queryFn: () => getJson(`/api/advisories/${encodeURIComponent(id)}`, AdvisoryDetail),
  });
}

export function cveQuery(cveId: string) {
  return queryOptions({
    queryKey: ["cve", cveId],
    queryFn: () => getJson(`/api/cves/${encodeURIComponent(cveId)}`, CveResult),
  });
}

export function healthQuery() {
  return queryOptions({
    queryKey: ["sources-health"],
    queryFn: () => getJson("/api/sources/health", z.array(SourceHealth)),
    // Crawl'lar cron'dan dışarıda çalışır; ekran açıkken kendini tazeler.
    refetchInterval: 30_000,
  });
}
