import type { Metadata } from "next";
import { Suspense } from "react";

import { SignInPanel } from "./sign-in-panel";

export const metadata: Metadata = { title: "Sign in" };

export default function SignInPage() {
  return (
    <Suspense fallback={null}>
      <SignInPanel />
    </Suspense>
  );
}
