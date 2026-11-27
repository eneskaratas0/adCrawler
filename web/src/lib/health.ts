// Kaynak sağlığı: durum türetme ve görünüm. Durum renkleri ayrılmıştır ve her zaman
// ikon + etiketle gelir; metin normal metin rengindedir (renk tek başına anlam taşımaz).
import { AlertTriangle, CheckCircle2, CircleDashed, Loader2, XCircle } from "lucide-react";

import type { RunStatus, SourceHealth } from "@/lib/api";

export type HealthState = "ok" | "failing" | "running" | "interrupted" | "never";

export function stateOf(source: SourceHealth): HealthState {
  const last = source.last_run;
  if (!last) return "never";
  if (last.status === "running") return "running";
  if (source.consecutive_failures > 0) {
    return last.status === "interrupted" ? "interrupted" : "failing";
  }
  return "ok";
}

export const STATE_STYLE = {
  ok: { label: "Healthy", icon: CheckCircle2, color: "text-status-good", stripe: "bg-status-good" },
  failing: {
    label: "Failing",
    icon: XCircle,
    color: "text-status-critical",
    stripe: "bg-status-critical",
  },
  interrupted: {
    label: "Interrupted",
    icon: AlertTriangle,
    color: "text-status-warning",
    stripe: "bg-status-warning",
  },
  running: { label: "Running", icon: Loader2, color: "text-primary", stripe: "bg-primary" },
  never: {
    label: "Never run",
    icon: CircleDashed,
    color: "text-muted-foreground",
    stripe: "bg-border",
  },
} satisfies Record<HealthState, { label: string; icon: unknown; color: string; stripe: string }>;

export const RUN_COLOR: Record<RunStatus, string> = {
  success: "bg-status-good",
  error: "bg-status-critical",
  interrupted: "bg-status-warning",
  running: "bg-primary motion-safe:animate-pulse",
};

// Sorunlu kaynaklar üstte: ekranı açan kişi önce neyin bozuk olduğunu görmek ister.
export const STATE_ORDER: Record<HealthState, number> = {
  failing: 0,
  interrupted: 1,
  running: 2,
  never: 3,
  ok: 4,
};

/** Tüm kaynakların en son çalıştırma zamanı (crawl en son ne zaman koştu?). */
export function lastCrawlAt(sources: SourceHealth[]): string | null {
  const times = sources.flatMap((s) => (s.last_run ? [s.last_run.started_at] : []));
  return times.length ? times.reduce((a, b) => (Date.parse(a) > Date.parse(b) ? a : b)) : null;
}
