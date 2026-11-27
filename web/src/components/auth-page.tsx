"use client";

import { TriangleAlert } from "lucide-react";
import type { ReactNode } from "react";
import { useSyncExternalStore } from "react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { wrongHostUrl } from "@/lib/auth";

const noSubscribe = () => () => {};

/** Sunucuda null, tarayıcıda gerçek değer; hydration uyuşmazlığı olmadan. */
function useWrongHostUrl(): string | null {
  return useSyncExternalStore(noSubscribe, wrongHostUrl, () => null);
}

/** Giriş/kayıt sayfalarının ortak çerçevesi: dar kart + IP adresi uyarısı. */
export function AuthPage({
  title,
  description,
  icon,
  children,
}: {
  title: string;
  description: ReactNode;
  icon: ReactNode;
  children: ReactNode;
}) {
  const fixUrl = useWrongHostUrl();
  return (
    <div className="mx-auto max-w-md space-y-5 pt-4 sm:pt-10">
      <div className="space-y-3 text-center">
        <div className="mx-auto grid size-11 place-items-center rounded-xl bg-primary/10 text-primary [&_svg]:size-5">
          {icon}
        </div>
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        <p className="text-sm text-balance text-muted-foreground">{description}</p>
      </div>
      {fixUrl && (
        <Alert>
          <TriangleAlert />
          <AlertTitle>Use localhost for passkeys</AlertTitle>
          <AlertDescription>
            Passkeys are tied to a domain name and do not work on an IP address.{" "}
            <a href={fixUrl} className="font-medium text-primary underline underline-offset-4">
              Open this page on localhost
            </a>
            .
          </AlertDescription>
        </Alert>
      )}
      <div className="rounded-lg border bg-card p-5 shadow-xs">{children}</div>
    </div>
  );
}

export function FormError({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <p role="alert" className="rounded-md bg-destructive/10 px-3 py-2 text-sm text-destructive">
      {message}
    </p>
  );
}
