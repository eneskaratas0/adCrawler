"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { KeyRound, LogIn, LogOut } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { ButtonLink } from "@/components/button-link";
import { Button } from "@/components/ui/button";
import { sessionQuery, signOut } from "@/lib/auth";

/** Başlıktaki oturum durumu: giriş bağlantısı ya da anahtarlar + çıkış. */
export function AuthStatus() {
  const { data } = useQuery(sessionQuery());
  const queryClient = useQueryClient();
  const router = useRouter();
  const [busy, setBusy] = useState(false);

  // API kapalıysa ya da yükleniyorsa sessiz kal; başlık okuma ekranlarını bloklamasın.
  if (!data) return null;

  if (!data.authenticated) {
    return (
      <ButtonLink variant="outline" size="sm" href="/sign-in">
        <LogIn data-icon="inline-start" />
        Sign in
      </ButtonLink>
    );
  }

  return (
    <div className="flex items-center gap-1">
      <ButtonLink variant="ghost" size="sm" href="/settings/keys" title={data.credential ? `Signed in with ${data.credential.label}` : undefined}>
        <KeyRound data-icon="inline-start" />
        <span className="hidden md:inline">Keys</span>
      </ButtonLink>
      <Button
        variant="ghost"
        size="sm"
        disabled={busy}
        onClick={async () => {
          setBusy(true);
          try {
            await signOut();
          } finally {
            // Anahtar listesi oturuma bağlı: yeniden çekilirse 401 döner; önbellekten at.
            queryClient.removeQueries({ queryKey: ["auth", "keys"] });
            await queryClient.invalidateQueries({ queryKey: ["auth", "session"] });
            setBusy(false);
            router.push("/");
          }
        }}
      >
        <LogOut data-icon="inline-start" />
        <span className="hidden md:inline">Sign out</span>
        <span className="sr-only md:hidden">Sign out</span>
      </Button>
    </div>
  );
}
