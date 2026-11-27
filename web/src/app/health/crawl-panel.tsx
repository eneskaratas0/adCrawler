"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  CheckCircle2,
  CircleDashed,
  Loader2,
  LogIn,
  Play,
  SkipForward,
  X,
  XCircle,
} from "lucide-react";
import { useEffect, useState } from "react";

import { FormError } from "@/components/auth-page";
import { ButtonLink } from "@/components/button-link";
import { Button } from "@/components/ui/button";
import { ApiError } from "@/lib/api";
import { describeAuthError, sessionQuery } from "@/lib/auth";
import {
  currentJobQuery,
  jobQuery,
  type SourceResult,
  startCrawl,
  summarize,
  useCrawlJob,
} from "@/lib/crawls";
import { cn } from "@/lib/utils";

/** Etkin işi izler: sayfa açıldığında sunucuda süren bir iş varsa onu sahiplenir. */
export function useActiveCrawl() {
  const { jobId, dismissed, track } = useCrawlJob();
  const current = useQuery(currentJobQuery());
  useEffect(() => {
    const job = current.data;
    if (job && !job.done && job.id !== jobId && job.id !== dismissed) track(job.id);
  }, [current.data, jobId, dismissed, track]);

  const job = useQuery({ ...jobQuery(jobId ?? ""), enabled: jobId !== null });
  const lost = job.error instanceof ApiError && job.error.status === 404;
  useEffect(() => {
    // API yeniden başlatıldı: iş kaydı yok. İzlemeyi bırak, sağlık verisi gerçeği gösterir.
    if (lost) useCrawlJob.getState().dismiss();
  }, [lost]);
  return jobId && !lost ? (job.data ?? null) : null;
}

/** Crawl başlatma — oturum yoksa giriş bağlantısı. Aynı anda tek iş: sürerken devre dışı. */
export function useStartCrawl() {
  const queryClient = useQueryClient();
  const track = useCrawlJob((s) => s.track);
  const [starting, setStarting] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function start(source?: string) {
    setStarting(source ?? "all");
    setError(null);
    try {
      const job = await startCrawl(source);
      queryClient.setQueryData(jobQuery(job.id).queryKey, job);
      track(job.id);
    } catch (e) {
      setError(describeAuthError(e));
      // Oturum bitmiş olabilir: başlıktaki durumu tazele.
      await queryClient.invalidateQueries({ queryKey: ["auth", "session"] });
    } finally {
      setStarting(null);
    }
  }
  return { start, starting, error };
}

export function CrawlPanel({
  starter,
}: {
  starter: ReturnType<typeof useStartCrawl>;
}) {
  const session = useQuery(sessionQuery());
  const job = useActiveCrawl();
  const dismiss = useCrawlJob((s) => s.dismiss);
  const queryClient = useQueryClient();

  const finishedId = job?.done ? job.id : null;
  useEffect(() => {
    // İş bitti: sağlık kartları, özet ve listeler yeni veriyi göstersin.
    if (!finishedId) return;
    void queryClient.invalidateQueries({ queryKey: ["sources-health"] });
    void queryClient.invalidateQueries({ queryKey: ["advisories"] });
    void queryClient.invalidateQueries({ queryKey: ["crawl", "current"] });
  }, [finishedId, queryClient]);

  const running = job !== null && !job.done;

  return (
    <section className="space-y-3 rounded-lg border bg-card p-4 shadow-xs" aria-label="Run a crawl">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <h2 className="font-medium">Run a crawl</h2>
          <p className="text-sm text-muted-foreground">
            Fetch the latest advisories now instead of waiting for the schedule.
          </p>
        </div>
        {session.data?.authenticated ? (
          <Button
            onClick={() => starter.start()}
            disabled={running || starter.starting !== null}
            className="shrink-0"
          >
            {starter.starting === "all" ? (
              <Loader2 data-icon="inline-start" className="motion-safe:animate-spin" />
            ) : (
              <Play data-icon="inline-start" />
            )}
            {running ? "Crawl in progress…" : "Run all sources"}
          </Button>
        ) : session.data ? (
          <ButtonLink variant="outline" href="/sign-in" className="shrink-0">
            <LogIn data-icon="inline-start" />
            Sign in to run crawls
          </ButtonLink>
        ) : null}
      </div>
      <FormError message={starter.error} />
      {job && <JobProgress job={job} onDismiss={dismiss} />}
    </section>
  );
}

const RESULT_ICON: Record<SourceResult["status"], { icon: typeof CheckCircle2; className: string; label: string }> = {
  queued: { icon: CircleDashed, className: "text-muted-foreground", label: "Waiting" },
  running: { icon: Loader2, className: "text-primary motion-safe:animate-spin", label: "Crawling" },
  success: { icon: CheckCircle2, className: "text-status-good", label: "Done" },
  error: { icon: XCircle, className: "text-status-critical", label: "Failed" },
  skipped: { icon: SkipForward, className: "text-status-warning", label: "Skipped" },
};

function JobProgress({
  job,
  onDismiss,
}: {
  job: NonNullable<ReturnType<typeof useActiveCrawl>>;
  onDismiss: () => void;
}) {
  const s = summarize(job);
  const percent = Math.round((s.finished / s.total) * 100);

  return (
    <div className="space-y-3 border-t pt-3">
      <div className="flex items-start justify-between gap-3">
        <p className="text-sm" aria-live="polite">
          {job.done ? (
            <>
              <span className="font-medium">Crawl finished.</span>{" "}
              <span className="tabular-nums">{s.newAdvisories}</span> new{" "}
              {s.newAdvisories === 1 ? "advisory" : "advisories"}
              {s.failed > 0 && <>, {s.failed} failed</>}
              {s.skipped > 0 && <>, {s.skipped} skipped</>}.
            </>
          ) : (
            <>
              <span className="font-medium">
                {/* İş başladı ama ilk kaynak henüz "running" değil (bağlantı açılıyor). */}
                {s.running ? `Crawling ${s.running.name}…` : "Starting…"}
              </span>{" "}
              <span className="text-muted-foreground tabular-nums">
                ({s.finished} of {s.total} done)
              </span>
            </>
          )}
        </p>
        {job.done && (
          <Button variant="ghost" size="icon-sm" onClick={onDismiss} aria-label="Dismiss crawl result">
            <X />
          </Button>
        )}
      </div>

      <div
        role="progressbar"
        aria-label="Crawl progress"
        aria-valuemin={0}
        aria-valuemax={s.total}
        aria-valuenow={s.finished}
        className="h-1.5 overflow-hidden rounded-full bg-muted"
      >
        <div
          className={cn(
            "h-full rounded-full transition-[width] duration-500 motion-reduce:transition-none",
            s.failed > 0 ? "bg-status-warning" : "bg-primary",
          )}
          style={{ width: `${percent}%` }}
        />
      </div>

      {job.results.length > 1 || job.done ? (
        <ul className="grid gap-x-6 gap-y-1.5 text-sm sm:grid-cols-2">
          {job.results.map((r) => {
            const style = RESULT_ICON[r.status];
            const Icon = style.icon;
            return (
              <li key={r.slug} className="flex min-w-0 items-start gap-2">
                <Icon className={cn("mt-0.5 size-4 shrink-0", style.className)} aria-hidden />
                <span className="min-w-0">
                  <span className="font-medium">{r.name}</span>{" "}
                  <span className="text-muted-foreground">
                    {r.status === "success"
                      ? `${r.new_count ?? 0} new`
                      : style.label.toLowerCase()}
                  </span>
                  {r.message && (
                    <span className="block truncate font-mono text-xs text-muted-foreground" title={r.message}>
                      {r.message}
                    </span>
                  )}
                </span>
              </li>
            );
          })}
        </ul>
      ) : null}
      {job.done && s.skipped > 0 && (
        <p className="flex items-start gap-1.5 text-xs text-muted-foreground">
          <AlertTriangle className="mt-0.5 size-3.5 shrink-0 text-status-warning" aria-hidden />
          Skipped sources were already being crawled by another run (for example, the scheduled
          one).
        </p>
      )}
    </div>
  );
}
