"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Fingerprint, KeyRound, Loader2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { ButtonLink } from "@/components/button-link";
import { AuthPage, FormError } from "@/components/auth-page";
import { ErrorAlert } from "@/components/query-state";
import { Button } from "@/components/ui/button";
import { describeAuthError, sessionQuery, signIn } from "@/lib/auth";

export function SignInPanel() {
  const { data: session, error: sessionError } = useQuery(sessionQuery());
  const queryClient = useQueryClient();
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSignIn() {
    setBusy(true);
    setError(null);
    try {
      await signIn();
      await queryClient.invalidateQueries({ queryKey: ["auth"] });
      router.push("/");
    } catch (e) {
      setError(describeAuthError(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthPage
      title="Sign in"
      icon={<Fingerprint />}
      description="Use your registered passkey or security key. Browsing advisories does not need a sign-in; running crawls and managing keys does."
    >
      {sessionError ? (
        <ErrorAlert error={sessionError} />
      ) : session?.authenticated ? (
        <div className="space-y-4 text-sm">
          <p className="flex items-center gap-2">
            <CheckCircle2 className="size-4 text-status-good" aria-hidden />
            You are signed in with <span className="font-medium">{session.credential?.label}</span>.
          </p>
          <ButtonLink variant="outline" href="/settings/keys">
            <KeyRound data-icon="inline-start" />
            Manage keys
          </ButtonLink>
        </div>
      ) : session && !session.has_credentials ? (
        <div className="space-y-3 text-sm">
          <p className="font-medium">No keys are registered yet.</p>
          <p className="text-muted-foreground">
            Run this in the project folder on this machine, then open the link it prints:
          </p>
          <pre className="overflow-x-auto rounded-md bg-muted px-3 py-2 font-mono text-xs">
            uv run advcrawler-auth enroll
          </pre>
          <p className="text-muted-foreground">
            The link is single-use and expires after 15 minutes.
          </p>
        </div>
      ) : (
        <div className="space-y-4">
          <Button className="h-10 w-full" onClick={handleSignIn} disabled={busy || !session}>
            {busy ? (
              <Loader2 data-icon="inline-start" className="motion-safe:animate-spin" />
            ) : (
              <KeyRound data-icon="inline-start" />
            )}
            {busy ? "Waiting for your key…" : "Sign in with a passkey"}
          </Button>
          <FormError message={error} />
          <p className="text-xs text-muted-foreground">
            Lost your key? Run <code className="font-mono">uv run advcrawler-auth enroll</code> on
            this machine to register a new one.
          </p>
        </div>
      )}
    </AuthPage>
  );
}
