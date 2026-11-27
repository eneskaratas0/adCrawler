import type { Metadata } from "next";

import { CveSearchForm } from "./cve-search-form";
import { RecentCves } from "./recent-cves";

export const metadata: Metadata = { title: "CVE lookup" };

export default function CvesPage() {
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">CVE lookup</h1>
        <p className="text-sm text-muted-foreground">
          Find every collected advisory that mentions a CVE, across all sources.
        </p>
      </div>
      <div className="rounded-lg border bg-card p-4 shadow-xs">
        <CveSearchForm />
      </div>
      <RecentCves />
    </div>
  );
}
