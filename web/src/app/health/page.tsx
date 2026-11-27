import type { Metadata } from "next";
import { Suspense } from "react";

import { RowsSkeleton } from "@/components/query-state";

import { HealthBoard } from "./health-board";

export const metadata: Metadata = { title: "Crawl health" };

export default function HealthPage() {
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Crawl health</h1>
        <p className="text-sm text-muted-foreground">
          The latest runs of each source. Refreshes every 30 seconds.
        </p>
      </div>
      {/* TanStack Query anlık zamanı okur; Suspense, bunu prerender dışında tutar. */}
      <Suspense fallback={<RowsSkeleton rows={4} />}>
        <HealthBoard />
      </Suspense>
    </div>
  );
}
