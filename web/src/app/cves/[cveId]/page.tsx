import { Suspense } from "react";

import { RowsSkeleton } from "@/components/query-state";

import { CveResultView } from "./cve-result";

export default function CvePage({ params }: PageProps<"/cves/[cveId]">) {
  return (
    <Suspense fallback={<RowsSkeleton rows={4} />}>
      {params.then(({ cveId }) => (
        <CveResultView rawId={safeDecode(cveId)} />
      ))}
    </Suspense>
  );
}

function safeDecode(value: string): string {
  try {
    return decodeURIComponent(value);
  } catch {
    // Bozuk % kodlaması: ham değer gösterilir, "geçersiz CVE" mesajı çıkar.
    return value;
  }
}
