import { Suspense } from "react";

import { RowsSkeleton } from "@/components/query-state";

import { AdvisoryDetailView } from "./advisory-detail";

export default function AdvisoryPage({ params }: PageProps<"/advisories/[id]">) {
  return (
    <Suspense fallback={<RowsSkeleton rows={4} />}>
      {params.then(({ id }) => (
        <AdvisoryDetailView id={id} />
      ))}
    </Suspense>
  );
}
