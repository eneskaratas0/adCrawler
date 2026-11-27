"use client";

import { useQuery } from "@tanstack/react-query";
import { Clock, Database } from "lucide-react";

import { StatTile, StatTileSkeleton } from "@/components/stat-tile";
import { healthQuery } from "@/lib/api";
import { formatNumber, localDateTime, timeAgo } from "@/lib/format";
import { lastCrawlAt, STATE_STYLE, stateOf } from "@/lib/health";

/** Liste ekranının üstündeki özet: kaç kayıt var, kaynaklar sağlıklı mı, en son ne zaman. */
export function Overview() {
  const { data, error } = useQuery(healthQuery());

  // Özet ikincil bilgidir; API hatası liste ekranında zaten gösteriliyor.
  if (error) return null;
  if (!data) {
    return (
      <div className="grid grid-cols-3 gap-2 sm:gap-3">
        <StatTileSkeleton />
        <StatTileSkeleton />
        <StatTileSkeleton />
      </div>
    );
  }

  const total = data.reduce((sum, s) => sum + s.advisory_count, 0);
  const states = data.map(stateOf);
  const healthy = states.filter((s) => s === "ok").length;
  const failing = states.filter((s) => s === "failing" || s === "interrupted").length;
  const worst = STATE_STYLE[failing ? "failing" : healthy === data.length ? "ok" : "never"];
  const lastCrawl = lastCrawlAt(data);

  return (
    <div className="grid grid-cols-3 gap-2 sm:gap-3">
      <StatTile
        label="Advisories"
        value={formatNumber(total)}
        detail={`from ${data.length} sources`}
        icon={Database}
      />
      <StatTile
        label="Healthy"
        value={
          <>
            {healthy}
            <span className="text-base font-normal text-muted-foreground"> / {data.length}</span>
          </>
        }
        detail={failing ? `${failing} need attention` : "All last runs succeeded"}
        icon={worst.icon}
        iconClassName={worst.color}
        href="/health"
      />
      <StatTile
        label="Last crawl"
        value={timeAgo(lastCrawl)}
        detail={localDateTime(lastCrawl)}
        icon={Clock}
        href="/health"
      />
    </div>
  );
}
