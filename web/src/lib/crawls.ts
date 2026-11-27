// Web'den crawl başlatma (crawler/api.py: /api/crawls). Başlatma oturum ister; iş durumu
// herkese açık okunur. Aktif işin kimliği Zustand'da tutulur: ilerleme paneli ve kaynak
// kartları aynı işi izler, sayfa yenilense de /api/crawls/current ile geri bulunur.
import { queryOptions } from "@tanstack/react-query";
import { z } from "zod";
import { create } from "zustand";

import { ApiError } from "@/lib/api";

export const SourceResult = z.object({
  slug: z.string(),
  name: z.string(),
  status: z.enum(["queued", "running", "success", "error", "skipped"]),
  new_count: z.number().nullable(),
  cve_links: z.number().nullable(),
  message: z.string().nullable(),
});
export type SourceResult = z.infer<typeof SourceResult>;

const Job = z.object({
  id: z.string(),
  started_at: z.string(),
  finished_at: z.string().nullable(),
  done: z.boolean(),
  results: z.array(SourceResult),
});
export type Job = z.infer<typeof Job>;

const POLL_MS = 1500;

async function readJson<T>(response: Response, schema: z.ZodType<T>): Promise<T> {
  return schema.parse(await response.json());
}

export function jobQuery(id: string) {
  return queryOptions({
    queryKey: ["crawl", "job", id],
    queryFn: async () => {
      const response = await fetch(`/api/crawls/${encodeURIComponent(id)}`);
      if (!response.ok) throw new ApiError(response.status, `Crawl job returned HTTP ${response.status}.`);
      return readJson(response, Job);
    },
    // İş bitene kadar sık sor; bitince dur. API yeniden başlarsa iş kaydı (bellekte) kaybolur
    // ve kimlik 404 döner: o zaman da dur. Geçici ağ hatasında sormaya devam et — yoksa
    // tek bir kesinti ilerlemeyi kalıcı olarak dondururdu.
    refetchInterval: (query) => {
      const gone = query.state.error instanceof ApiError && query.state.error.status === 404;
      return query.state.data?.done || gone ? false : POLL_MS;
    },
  });
}

export function currentJobQuery() {
  return queryOptions({
    queryKey: ["crawl", "current"],
    queryFn: async () => {
      const response = await fetch("/api/crawls/current");
      if (!response.ok) throw new ApiError(response.status, `HTTP ${response.status}`);
      return readJson(response, Job.nullable());
    },
  });
}

/** Crawl başlatır; zaten bir iş sürüyorsa (409) o işi döner — kullanıcı onu izler. */
export async function startCrawl(source?: string): Promise<Job> {
  let response: Response;
  try {
    response = await fetch("/api/crawls", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ source: source ?? null }),
    });
  } catch {
    throw new ApiError(0, "The API could not be reached.");
  }
  if (response.status === 409) {
    const body = (await response.json()) as { detail?: { job?: unknown } };
    return Job.parse(body.detail?.job);
  }
  if (!response.ok) {
    const detail = await response
      .json()
      .then((b: { detail?: unknown }) => (typeof b.detail === "string" ? b.detail : null))
      .catch(() => null);
    throw new ApiError(
      response.status,
      response.status === 401
        ? "Your session has ended. Sign in again to run crawls."
        : (detail ?? `Starting the crawl failed (HTTP ${response.status}).`),
    );
  }
  return readJson(response, Job);
}

type CrawlJobState = {
  jobId: string | null;
  dismissed: string | null;
  track: (id: string) => void;
  dismiss: () => void;
};

export const useCrawlJob = create<CrawlJobState>()((set) => ({
  jobId: null,
  dismissed: null,
  track: (id) => set({ jobId: id, dismissed: null }),
  // İdempotent: birden çok bileşen aynı anda çağırabilir. İkinci çağrı `dismissed`'ı null'a
  // çekseydi, sayfa aynı (kaybolmuş) işi yeniden izlemeye başlar ve döngüye girerdi.
  dismiss: () => set((s) => (s.jobId ? { jobId: null, dismissed: s.jobId } : s)),
}));

export function summarize(job: Job) {
  const finished = job.results.filter((r) => !["queued", "running"].includes(r.status)).length;
  const count = (status: SourceResult["status"]) =>
    job.results.filter((r) => r.status === status).length;
  return {
    total: job.results.length,
    finished,
    newAdvisories: job.results.reduce((sum, r) => sum + (r.new_count ?? 0), 0),
    succeeded: count("success"),
    failed: count("error"),
    skipped: count("skipped"),
    running: job.results.find((r) => r.status === "running") ?? null,
  };
}
