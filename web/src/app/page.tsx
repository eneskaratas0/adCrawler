import { Suspense } from "react";

import { RowsSkeleton } from "@/components/query-state";

import { AdvisoryBrowser } from "./advisory-browser";

export default function Home() {
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Advisories</h1>
        <p className="text-sm text-muted-foreground">
          Security advisories collected from national CERTs and vendor PSIRTs.
        </p>
      </div>
      {/* useSearchParams: tarayıcıda URL'e göre render edilir. */}
      <Suspense fallback={<RowsSkeleton />}>
        <AdvisoryBrowser />
      </Suspense>
    </div>
  );
}
