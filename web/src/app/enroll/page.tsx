import type { Metadata } from "next";
import { Suspense } from "react";

import { EnrollPanel } from "./enroll-panel";

export const metadata: Metadata = { title: "Register a key" };

export default function EnrollPage() {
  return (
    <Suspense fallback={null}>
      <EnrollPanel />
    </Suspense>
  );
}
