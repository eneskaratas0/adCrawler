"use client";

import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, CircleDashed, Loader2, XCircle } from "lucide-react";
import Link from "next/link";

import { ErrorAlert, RowsSkeleton } from "@/components/query-state";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { healthQuery, type Run, type RunStatus, type SourceHealth } from "@/lib/api";
import { formatClock, formatNumber, localDateTime, timeAgo } from "@/lib/format";
import { cn } from "@/lib/utils";

type State = "ok" | "failing" | "running" | "interrupted" | "never";

function stateOf(source: SourceHealth): State {
  const last = source.last_run;
  if (!last) return "never";
  if (last.status === "running") return "running";
  if (source.consecutive_failures > 0) {
    return last.status === "interrupted" ? "interrupted" : "failing";
  }
  return "ok";
}

const STATE_STYLE: Record<State, { label: string; icon: typeof CheckCircle2; className: string }> = {
  ok: {
    label: "Healthy",
    icon: CheckCircle2,
    className: "bg-emerald-500/10 text-emerald-700 dark:text-emerald-400",
  },
  failing: {
    label: "Failing",
    icon: XCircle,
    className: "bg-destructive/10 text-destructive",
  },
  interrupted: {
    label: "Interrupted",
    icon: AlertTriangle,
    className: "bg-amber-500/10 text-amber-700 dark:text-amber-400",
  },
  running: {
    label: "Running",
    icon: Loader2,
    className: "bg-sky-500/10 text-sky-700 dark:text-sky-400",
  },
  never: {
    label: "Never run",
    icon: CircleDashed,
    className: "bg-muted text-muted-foreground",
  },
};

const RUN_COLOR: Record<RunStatus, string> = {
  success: "bg-emerald-500",
  error: "bg-destructive",
  interrupted: "bg-amber-500",
  running: "bg-sky-500 animate-pulse",
};

// Sorunlu kaynaklar üstte: ekranı açan kişi önce neyin bozuk olduğunu görmek ister.
const ORDER: Record<State, number> = { failing: 0, interrupted: 1, running: 2, never: 3, ok: 4 };

export function HealthBoard() {
  const { data, error, isPending, dataUpdatedAt } = useQuery(healthQuery());

  if (error) return <ErrorAlert error={error} />;
  if (isPending) return <RowsSkeleton rows={4} />;

  const sources = [...data].sort((a, b) => ORDER[stateOf(a)] - ORDER[stateOf(b)]);
  const counts = sources.reduce(
    (acc, s) => ({ ...acc, [stateOf(s)]: (acc[stateOf(s)] ?? 0) + 1 }),
    {} as Partial<Record<State, number>>,
  );
  const problems = (counts.failing ?? 0) + (counts.interrupted ?? 0);

  return (
    <div className="space-y-4">
      <p className="text-sm" aria-live="polite">
        {problems === 0 ? (
          <span className="text-emerald-700 dark:text-emerald-400">
            All {sources.length} sources are healthy.
          </span>
        ) : (
          <span className="text-destructive">
            {problems} of {sources.length} sources need attention.
          </span>
        )}{" "}
        <span className="text-muted-foreground">
          Updated {formatClock(dataUpdatedAt)}.
        </span>
      </p>
      <div className="grid gap-4 md:grid-cols-2">
        {sources.map((source) => (
          <SourceCard key={source.slug} source={source} />
        ))}
      </div>
    </div>
  );
}

function SourceCard({ source }: { source: SourceHealth }) {
  const state = stateOf(source);
  const style = STATE_STYLE[state];
  const Icon = style.icon;
  const last = source.last_run;

  return (
    <Card>
      <CardHeader>
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0 space-y-1">
            <CardTitle className="truncate">{source.name}</CardTitle>
            <CardDescription className="font-mono text-xs">{source.slug}</CardDescription>
          </div>
          <Badge className={cn("shrink-0", style.className)}>
            <Icon data-icon="inline-start" className={state === "running" ? "animate-spin" : ""} />
            {style.label}
          </Badge>
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        <dl className="grid grid-cols-3 gap-3 text-sm">
          <div>
            <dt className="text-muted-foreground">Last run</dt>
            <dd className="font-medium" title={localDateTime(last?.started_at ?? null)}>
              {timeAgo(last?.started_at ?? null)}
            </dd>
          </div>
          <div>
            <dt className="text-muted-foreground">Last success</dt>
            <dd className="font-medium" title={localDateTime(source.last_success_at)}>
              {timeAgo(source.last_success_at)}
            </dd>
          </div>
          <div>
            <dt className="text-muted-foreground">Advisories</dt>
            <dd className="font-medium tabular-nums">
              <Link href={`/?source=${source.slug}`} className="hover:underline">
                {formatNumber(source.advisory_count)}
              </Link>
            </dd>
          </div>
        </dl>

        {state === "failing" || state === "interrupted" ? (
          <div className="rounded-md bg-destructive/5 p-3 text-sm">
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
            Last run found {last.new_count ?? 0} new{" "}
            {last.new_count === 1 ? "advisory" : "advisories"}.
          </p>
        ) : null}

        {source.recent_runs.length > 0 && <RunStrip runs={source.recent_runs} />}
      </CardContent>
    </Card>
  );
}

function RunStrip({ runs }: { runs: Run[] }) {
  // API en yeniyi önce verir; şerit soldan sağa eskiden yeniye okunur.
  const ordered = [...runs].reverse();
  return (
    <div className="space-y-1.5">
      <p className="text-xs text-muted-foreground">Last {runs.length} runs, oldest first</p>
      <div className="flex gap-1">
        {ordered.map((run) => (
          <Tooltip key={run.id}>
            <TooltipTrigger
              aria-label={`${run.status} at ${localDateTime(run.started_at)}`}
              className={cn("h-5 w-3 rounded-sm", RUN_COLOR[run.status])}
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
    </div>
  );
}
