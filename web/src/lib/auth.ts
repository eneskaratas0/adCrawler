// Passkey girişi (crawler/auth.py). Tarayıcı tarafı WebAuthn çağrılarını SimpleWebAuthn
// yapar; sunucu challenge'ı üretir ve yanıtı doğrular. Oturum HttpOnly çerezdedir: bu
// dosyadaki kod belirteci hiç görmez, yalnızca /api/auth/session'dan durumu okur.
import { startAuthentication, startRegistration } from "@simplewebauthn/browser";
import { queryOptions } from "@tanstack/react-query";
import { z } from "zod";

import { ApiError } from "@/lib/api";

const Key = z.object({
  id: z.number(),
  label: z.string(),
  transports: z.array(z.string()),
  created_at: z.string(),
  last_used_at: z.string().nullable(),
  current: z.boolean(),
});
export type Key = z.infer<typeof Key>;

const SessionInfo = z.object({
  authenticated: z.boolean(),
  expires_at: z.string().nullable(),
  credential: Key.nullable(),
  has_credentials: z.boolean(),
  rp_id: z.string(),
});
export type SessionInfo = z.infer<typeof SessionInfo>;

async function request<T>(
  method: "GET" | "POST" | "DELETE",
  path: string,
  schema: z.ZodType<T>,
  body?: unknown,
): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, {
      method,
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "The API could not be reached.");
  }
  if (!response.ok) {
    // FastAPI hataları {"detail": "..."} döner; doğrulama hataları detail'de liste döner.
    const detail = await response
      .json()
      .then((b: { detail?: unknown }) => (typeof b.detail === "string" ? b.detail : null))
      .catch(() => null);
    throw new ApiError(response.status, detail ?? `${path} returned HTTP ${response.status}.`);
  }
  return schema.parse(await response.json());
}

// Seçenekler sunucunun ürettiği WebAuthn JSON'u; yapıyı SimpleWebAuthn doğrular.
const AnyJson = z.record(z.string(), z.unknown());

export function sessionQuery() {
  return queryOptions({
    queryKey: ["auth", "session"],
    queryFn: () => request("GET", "/api/auth/session", SessionInfo),
    staleTime: 60_000,
  });
}

export function keysQuery() {
  return queryOptions({
    queryKey: ["auth", "keys"],
    queryFn: () => request("GET", "/api/auth/credentials", z.array(Key)),
  });
}

export async function signIn(): Promise<void> {
  const options = await request("POST", "/api/auth/login/options", AnyJson);
  // eslint-disable-next-line @typescript-eslint/no-explicit-any -- sunucu JSON'u, kütüphane doğrular
  const credential = await startAuthentication({ optionsJSON: options as any });
  await request("POST", "/api/auth/login/verify", AnyJson, { credential });
}

/** Yeni anahtar kaydı: ya kayıt bağlantısının belirteciyle ya da açık oturumla. */
export async function registerKey(label: string, enrollmentToken?: string): Promise<void> {
  const options = await request("POST", "/api/auth/register/options", AnyJson, {
    label,
    enrollment_token: enrollmentToken ?? null,
  });
  // eslint-disable-next-line @typescript-eslint/no-explicit-any -- sunucu JSON'u, kütüphane doğrular
  const credential = await startRegistration({ optionsJSON: options as any });
  await request("POST", "/api/auth/register/verify", AnyJson, { credential });
}

export async function signOut(): Promise<void> {
  await request("POST", "/api/auth/logout", AnyJson);
}

export async function removeKey(id: number): Promise<{ signed_out: boolean }> {
  return request(
    "DELETE",
    `/api/auth/credentials/${id}`,
    z.object({ deleted: z.number(), signed_out: z.boolean() }),
  );
}

/** Passkey'ler IP adresinde çalışmaz (RP ID bir alan adı olmalı). */
export function wrongHostUrl(): string | null {
  if (typeof window === "undefined") return null;
  const { hostname, port, pathname, protocol } = window.location;
  // location.hostname IPv6'yı köşeli parantezle verir ("[::1]"); parantezsiz yalnızca
  // a-f harflerinden oluşan adlar ("cafe", "feed") IP sayılmamalı.
  if (!/^(\d{1,3}\.){3}\d{1,3}$|^\[[0-9a-f:]+\]$/i.test(hostname)) return null;
  return `${protocol}//localhost${port ? `:${port}` : ""}${pathname}`;
}

/** WebAuthn ve API hatalarını kullanıcıya söylenecek cümleye çevirir. */
export function describeAuthError(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error) {
    // SimpleWebAuthn hataları DOMException adını `name`'de ya da `cause`'da taşır.
    const name = (error.cause as Error | undefined)?.name ?? error.name;
    switch (name) {
      case "NotAllowedError":
        return "The request was cancelled or timed out. Try again and touch your key when it blinks.";
      case "InvalidStateError":
        return "This key is already registered.";
      case "SecurityError":
        return "Passkeys need a domain name. Open the site at http://localhost:3000, not 127.0.0.1.";
      case "NotSupportedError":
        return "This browser or key does not support the requested passkey type.";
    }
    return error.message;
  }
  return String(error);
}
