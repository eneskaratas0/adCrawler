"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { KeyRound, LogIn, Trash2, Usb } from "lucide-react";
import { useState } from "react";

import { ButtonLink } from "@/components/button-link";
import { FormError } from "@/components/auth-page";
import { KeyLabelForm } from "@/components/key-label-form";
import { ErrorAlert, RowsSkeleton } from "@/components/query-state";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { describeAuthError, type Key, keysQuery, registerKey, removeKey, sessionQuery } from "@/lib/auth";
import { localDateTime, timeAgo } from "@/lib/format";

const TRANSPORT_LABEL: Record<string, string> = {
  usb: "USB",
  nfc: "NFC",
  ble: "Bluetooth",
  internal: "This device",
  hybrid: "Phone",
};

export function KeysManager() {
  const session = useQuery(sessionQuery());

  if (session.error) return <ErrorAlert error={session.error} />;
  if (!session.data) return <RowsSkeleton rows={3} />;
  if (!session.data.authenticated) {
    return (
      <div className="flex flex-col items-start gap-3 rounded-lg border bg-card p-5 shadow-xs">
        <p className="text-sm">Sign in to see and manage your keys.</p>
        <ButtonLink href="/sign-in">
          <LogIn data-icon="inline-start" />
          Sign in
        </ButtonLink>
      </div>
    );
  }
  return <KeyList />;
}

function KeyList() {
  const { data: keys, error, isPending } = useQuery(keysQuery());
  const queryClient = useQueryClient();
  const [adding, setAdding] = useState(false);
  const [addError, setAddError] = useState<string | null>(null);
  const [formKey, setFormKey] = useState(0);

  async function handleAdd(label: string) {
    setAdding(true);
    setAddError(null);
    try {
      await registerKey(label);
      setFormKey((k) => k + 1); // formu temizle
      await queryClient.invalidateQueries({ queryKey: ["auth"] });
    } catch (e) {
      setAddError(describeAuthError(e));
    } finally {
      setAdding(false);
    }
  }

  if (error) return <ErrorAlert error={error} />;
  if (isPending) return <RowsSkeleton rows={3} />;

  return (
    <div className="grid grid-cols-1 items-start gap-5 lg:grid-cols-[minmax(0,1fr)_20rem]">
      <ul className="divide-y overflow-hidden rounded-lg border bg-card shadow-xs">
        {keys.map((key) => (
          <KeyRow key={key.id} item={key} onlyKey={keys.length === 1} />
        ))}
      </ul>

      <section className="space-y-3 rounded-lg border bg-card p-5 shadow-xs">
        <h2 className="font-medium">Add a key</h2>
        <p className="text-sm text-muted-foreground">
          A second key is your backup: if you lose one, you can still sign in.
        </p>
        <KeyLabelForm key={formKey} submitLabel="Add key" busy={adding} onSubmit={handleAdd} />
        <FormError message={addError} />
      </section>
    </div>
  );
}

function KeyRow({ item, onlyKey }: { item: Key; onlyKey: boolean }) {
  const queryClient = useQueryClient();
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleRemove() {
    setBusy(true);
    setError(null);
    try {
      const { signed_out } = await removeKey(item.id);
      // Silinen anahtar bu oturumunsa oturum da bitti: anahtar listesini yeniden çekmek 401
      // döner ve bir an hata gösterirdi; önbellekten at, yalnızca oturumu tazele.
      if (signed_out) queryClient.removeQueries({ queryKey: ["auth", "keys"] });
      await queryClient.invalidateQueries({ queryKey: signed_out ? ["auth", "session"] : ["auth"] });
    } catch (e) {
      setError(describeAuthError(e));
      setConfirming(false);
    } finally {
      setBusy(false);
    }
  }

  const transports = item.transports.map((t) => TRANSPORT_LABEL[t] ?? t);
  return (
    <li className="flex flex-wrap items-start gap-x-4 gap-y-2 p-4">
      <div className="grid size-9 shrink-0 place-items-center rounded-md bg-muted text-muted-foreground">
        {item.transports.includes("usb") ? <Usb className="size-4" /> : <KeyRound className="size-4" />}
      </div>
      <div className="min-w-0 flex-1 space-y-1">
        <p className="flex flex-wrap items-center gap-2 font-medium">
          <span className="break-words">{item.label}</span>
          {item.current && (
            <Badge className="bg-primary/12 text-primary">Signed in with this key</Badge>
          )}
        </p>
        <p className="text-xs text-muted-foreground">
          Added <span title={localDateTime(item.created_at)}>{timeAgo(item.created_at)}</span> ·
          Last used{" "}
          <span title={localDateTime(item.last_used_at)}>{timeAgo(item.last_used_at)}</span>
          {transports.length > 0 && <> · {transports.join(", ")}</>}
        </p>
        <FormError message={error} />
      </div>
      <div className="flex shrink-0 items-center gap-2">
        {confirming ? (
          <>
            <Button variant="ghost" size="sm" onClick={() => setConfirming(false)} disabled={busy}>
              Cancel
            </Button>
            <Button variant="destructive" size="sm" onClick={handleRemove} disabled={busy}>
              {item.current ? "Remove and sign out" : "Remove"}
            </Button>
          </>
        ) : (
          <Button
            variant="ghost"
            size="sm"
            onClick={() => setConfirming(true)}
            disabled={onlyKey}
            title={onlyKey ? "Add another key before removing your only one" : undefined}
            aria-label={`Remove ${item.label}`}
          >
            <Trash2 data-icon="inline-start" />
            Remove
          </Button>
        )}
      </div>
    </li>
  );
}
