"use client";

import { useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, KeyRound, ShieldPlus } from "lucide-react";
import { useState, useSyncExternalStore } from "react";

import { ButtonLink } from "@/components/button-link";
import { AuthPage, FormError } from "@/components/auth-page";
import { KeyLabelForm } from "@/components/key-label-form";
import { describeAuthError, registerKey } from "@/lib/auth";

const noSubscribe = () => () => {};

// Belirteç URL'in # kısmında (advcrawler-auth enroll): sunucuya hiç gitmez. İlk okumada
// alınıp adres çubuğundan silinir; geçmişte ve ekran görüntülerinde kalmasın.
let capturedToken: string | null = null;
function readToken(): string | null {
  if (capturedToken === null) {
    const match = /(?:^#|&)token=([A-Za-z0-9_-]+)/.exec(window.location.hash);
    if (match) {
      capturedToken = match[1];
      window.history.replaceState(null, "", window.location.pathname);
    }
  }
  return capturedToken;
}

export function EnrollPanel() {
  const token = useSyncExternalStore(noSubscribe, readToken, () => null);
  const queryClient = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);

  async function handleEnroll(label: string) {
    if (!token) return;
    setBusy(true);
    setError(null);
    try {
      await registerKey(label, token);
      capturedToken = null; // tek kullanımlık; yenilemede eski belirteç denenmesin
      await queryClient.invalidateQueries({ queryKey: ["auth"] });
      setDone(label);
    } catch (e) {
      setError(describeAuthError(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthPage
      title="Register a key"
      icon={<ShieldPlus />}
      description="Add a passkey or security key for signing in to AdvCrawler."
    >
      {done ? (
        <div className="space-y-4 text-sm">
          <p className="flex items-center gap-2 font-medium">
            <CheckCircle2 className="size-4 text-status-good" aria-hidden />
            “{done}” is registered and you are signed in.
          </p>
          <p className="text-muted-foreground">
            Consider adding a second key as a backup, so losing one does not lock you out.
          </p>
          <ButtonLink href="/settings/keys">
            <KeyRound data-icon="inline-start" />
            Manage keys
          </ButtonLink>
        </div>
      ) : token ? (
        <div className="space-y-4">
          <KeyLabelForm submitLabel="Register key" busy={busy} onSubmit={handleEnroll} />
          <FormError message={error} />
        </div>
      ) : (
        <div className="space-y-3 text-sm">
          <p className="font-medium">This page needs an enrollment link.</p>
          <p className="text-muted-foreground">
            Run this in the project folder on this machine and open the link it prints:
          </p>
          <pre className="overflow-x-auto rounded-md bg-muted px-3 py-2 font-mono text-xs">
            uv run advcrawler-auth enroll
          </pre>
        </div>
      )}
    </AuthPage>
  );
}
