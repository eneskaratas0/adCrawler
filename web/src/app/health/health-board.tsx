"use client";

import { useQuery } from "@tanstack/react-query";
import { Clock, Database, ExternalLink, Loader2, Play } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

import { ErrorAlert, RowsSkeleton } from "@/components/query-state";
import { SourceLabel } from "@/components/source-label";
import { StatTile } from "@/components/stat-tile";
import { Button } from "@/components/ui/button";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { healthQuery, type Run, type SourceHealth } from "@/lib/api";
import { sessionQuery } from "@/lib/auth";
import type { SourceResult } from "@/lib/crawls";
import { formatClock, formatNumber, localDateTime, timeAgo } from "@/lib/format";
import { lastCrawlAt, RUN_COLOR, STATE_ORDER, STATE_STYLE, stateOf } from "@/lib/health";
import { cn } from "@/lib/utils";

import { CrawlPanel, useActiveCrawl, useStartCrawl } from "./crawl-panel";

export function HealthBoard() {
  const job = useActiveCrawl();
  const crawling = job !== null && !job.done;
  // Crawl sürerken kartlar her kaynak bittikçe güncellensin.
  const { data, error, isPending, dataUpdatedAt, isFetching } = useQuery({
    ...healthQuery(),
    refetchInterval: crawling ? 2_000 : 30_000,
  });
  const session = useQuery(sessionQuery());
  const starter = useStartCrawl();
  const canRun = Boolean(session.data?.authenticated);

  if (error) return <ErrorAlert error={error} />;
  if (isPending) return <RowsSkeleton rows={4} />;

  const sources = [...data].sort((a, b) => STATE_ORDER[stateOf(a)] - STATE_ORDER[stateOf(b)]);
  const states = sources.map(stateOf);
  const healthy = states.filter((s) => s === "ok").length;
  const problems = states.filter((s) => s === "failing" || s === "interrupted").length;
  const summary = STATE_STYLE[problems ? "failing" : healthy === sources.length ? "ok" : "never"];
  const lastCrawl = lastCrawlAt(sources);

  return (
    <div className="space-y-5">
      <div className="grid grid-cols-3 gap-2 sm:gap-3">
        <StatTile
          label="Healthy"
          value={
            <>
              {healthy}
              <span className="text-base font-normal text-muted-foreground">
                {" "}
                / {sources.length}
              </span>
            </>
          }
          detail={problems ? `${problems} need attention` : "All last runs succeeded"}
          icon={summary.icon}
          iconClassName={summary.color}
        />
        <StatTile
          label="Last crawl"
          value={timeAgo(lastCrawl)}
          detail={localDateTime(lastCrawl)}
          icon={Clock}
        />
        <StatTile
          label="Advisories"
          value={formatNumber(sources.reduce((sum, s) => sum + s.advisory_count, 0))}
          detail="across all sources"
          icon={Database}
          href="/"
        />
      </div>

      <CrawlPanel starter={starter} />

      <p className="text-xs text-muted-foreground" aria-live="polite">
        Updated {formatClock(dataUpdatedAt)}
        {isFetching ? " · refreshing…" : ""}
      </p>

      <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
        {sources.map((source) => (
          <SourceCard
            key={source.slug}
            source={source}
            canRun={canRun}
            busy={crawling || starter.starting !== null}
            starting={starter.starting === source.slug}
            jobResult={crawling ? job.results.find((r) => r.slug === source.slug) : undefined}
            onRun={() => starter.start(source.slug)}
          />
        ))}
      </div>
    </div>
  );
}

function SourceCard({
  source,
  canRun,
  busy,
  starting,
  jobResult,
  onRun,
}: {
  source: SourceHealth;
  canRun: boolean;
  busy: boolean;
  starting: boolean;
  jobResult?: SourceResult;
  onRun: () => void;
}) {
  const state = stateOf(source);
  const style = STATE_STYLE[state];
  const Icon = style.icon;
  const last = source.last_run;
  const troubled = state === "failing" || state === "interrupted";

  return (
    <article className="relative overflow-hidden rounded-lg border bg-card shadow-xs">
      {/* Sol şerit: duruma göre renk; anlamı yanındaki ikon + etiket taşır. */}
      <span aria-hidden className={cn("absolute inset-y-0 left-0 w-1", style.stripe)} />
      <div className="space-y-4 py-4 pr-4 pl-5">
        <header className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <h2 className="font-semibold text-balance">
              <SourceLabel slug={source.slug} name={source.name} />
            </h2>
            <a
              href={source.feed_url}
              target="_blank"
              rel="noopener noreferrer"
              className="mt-0.5 inline-flex max-w-full items-center gap-1 font-mono text-xs text-muted-foreground hover:text-foreground"
            >
              <span className="truncate">{source.slug}</span>
              <ExternalLink className="size-3 shrink-0" aria-hidden />
              <span className="sr-only">Open the {source.name} feed</span>
            </a>
          </div>
          <div className="flex shrink-0 items-center gap-1.5">
          {canRun && (
            <Button
              variant="ghost"
              size="xs"
              onClick={onRun}
              disabled={busy}
              aria-label={
                jobResult?.status === "running"
                  ? `Crawling ${source.name}`
                  : jobResult?.status === "queued"
                    ? `${source.name} is queued`
                    : `Run a crawl of ${source.name}`
              }
            >
              {starting || jobResult?.status === "running" ? (
                <Loader2 data-icon="inline-start" className="motion-safe:animate-spin" />
              ) : (
                <Play data-icon="inline-start" />
              )}
              {jobResult?.status === "running"
                ? "Crawling…"
                : jobResult?.status === "queued"
                  ? "Queued"
                  : "Run"}
            </Button>
          )}
          <span className="inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-xs font-medium">
            <Icon
              aria-hidden
              className={cn(
                "size-3.5",
                style.color,
                state === "running" && "motion-safe:animate-spin",
              )}
            />
            {style.label}
          </span>
          </div>
        </header>

        <dl className="grid grid-cols-3 gap-3 text-sm">
          <Fact label="Last run" title={localDateTime(last?.started_at ?? null)}>
            {timeAgo(last?.started_at ?? null)}
          </Fact>
          <Fact label="Last success" title={localDateTime(source.last_success_at)}>
            {timeAgo(source.last_success_at)}
          </Fact>
          <Fact label="Advisories">
            <Link href={`/?source=${source.slug}`} className="hover:text-primary hover:underline">
              {formatNumber(source.advisory_count)}
            </Link>
          </Fact>
        </dl>

        {troubled ? (
          <div className="rounded-md border border-destructive/20 bg-destructive/5 p-3 text-sm">
            <p className="font-medium">
              {source.consecutive_failures} failed{" "}
              {source.consecutive_failures === 1 ? "run" : "runs"} in a row
            </p>
            {last?.error_message && (
              <p className="mt-1 font-mono text-xs break-words text-muted-foreground">
                {last.error_message}
              </p>
            )}
          </div>
        ) : last?.status === "success" ? (
          <p className="text-sm text-muted-foreground">
            Last run found{" "}
            <span className="font-medium text-foreground tabular-nums">{last.new_count ?? 0}</span>{" "}
            new {last.new_count === 1 ? "advisory" : "advisories"}.
          </p>
        ) : null}

        {source.recent_runs.length > 0 && <RunStrip runs={source.recent_runs} />}
      </div>
    </article>
  );
}

function Fact({
  label,
  title,
  children,
}: {
  label: string;
  title?: string;
  children: ReactNode;
}) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="truncate font-medium tabular-nums" title={title}>
        {children}
      </dd>
    </div>
  );
}

function RunStrip({ runs }: { runs: Run[] }) {
  // API en yeniyi önce verir; şerit soldan sağa eskiden yeniye okunur.
  const ordered = [...runs].reverse();
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
      <span className="shrink-0 text-xs text-muted-foreground">Last {runs.length} runs</span>
      <div className="flex items-center gap-[3px]">
        {ordered.map((run) => (
          <Tooltip key={run.id}>
            <TooltipTrigger
              aria-label={`${run.status} at ${localDateTime(run.started_at)}`}
              className={cn(
                "h-4 w-2.5 rounded-[3px] transition-transform motion-safe:hover:scale-y-125 motion-safe:focus-visible:scale-y-125",
                RUN_COLOR[run.status],
              )}
            />
            <TooltipContent className="flex-col items-start gap-0.5">
              <p className="font-medium capitalize">{run.status}</p>
              <p>{localDateTime(run.started_at)}</p>
              {run.status === "success" && <p>{run.new_count ?? 0} new</p>}
              {run.error_message && <p className="max-w-64 break-words">{run.error_message}</p>}
            </TooltipContent>
          </Tooltip>
        ))}
      </div>
      <span className="text-xs text-muted-foreground">oldest → newest</span>
    </div>
  );
}
