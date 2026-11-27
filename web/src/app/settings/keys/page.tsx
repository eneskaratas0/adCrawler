import type { Metadata } from "next";
import { Suspense } from "react";

import { RowsSkeleton } from "@/components/query-state";

import { KeysManager } from "./keys-manager";

export const metadata: Metadata = { title: "Security keys" };

export default function KeysPage() {
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Security keys</h1>
        <p className="text-sm text-muted-foreground">
          Passkeys and security keys that can sign in to AdvCrawler.
        </p>
      </div>
      <Suspense fallback={<RowsSkeleton rows={3} />}>
        <KeysManager />
      </Suspense>
    </div>
  );
}
