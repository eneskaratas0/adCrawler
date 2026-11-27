import { Suspense } from "react";

import { RowsSkeleton } from "@/components/query-state";

import { AdvisoryBrowser } from "./advisory-browser";
import { Overview } from "./overview";

export default function Home() {
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Advisories</h1>
        <p className="text-sm text-muted-foreground">
          Security advisories collected from national CERTs and vendor PSIRTs.
        </p>
      </div>
      {/* Overview TanStack Query ile anlık zamanı okur; Suspense prerender dışında tutar. */}
      <Suspense fallback={null}>
        <Overview />
      </Suspense>
      {/* useSearchParams: tarayıcıda URL'e göre render edilir. */}
      <Suspense fallback={<RowsSkeleton />}>
        <AdvisoryBrowser />
      </Suspense>
    </div>
  );
}
