"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { KeyRound, Loader2 } from "lucide-react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

// crawler/auth.py Label ile aynı sınır.
const schema = z.object({
  label: z.string().trim().min(1, "Give the key a name.").max(60, "Keep it under 60 characters."),
});

/** Anahtara ad verip kaydı başlatan form (kayıt sayfası ve anahtar yönetimi). */
export function KeyLabelForm({
  submitLabel,
  busy,
  onSubmit,
  defaultLabel = "",
}: {
  submitLabel: string;
  busy: boolean;
  onSubmit: (label: string) => void;
  defaultLabel?: string;
}) {
  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<z.input<typeof schema>, unknown, z.output<typeof schema>>({
    resolver: zodResolver(schema),
    defaultValues: { label: defaultLabel },
  });

  return (
    <form onSubmit={handleSubmit(({ label }) => onSubmit(label))} className="space-y-3" noValidate>
      <div className="space-y-1.5">
        <Label htmlFor="key-label">Key name</Label>
        <Input
          id="key-label"
          placeholder="e.g. YubiKey 5C, Windows Hello"
          autoComplete="off"
          maxLength={60}
          aria-invalid={errors.label ? true : undefined}
          aria-describedby={errors.label ? "key-label-error" : "key-label-help"}
          {...register("label")}
        />
        {errors.label ? (
          <p id="key-label-error" className="text-sm text-destructive">
            {errors.label.message}
          </p>
        ) : (
          <p id="key-label-help" className="text-xs text-muted-foreground">
            Helps you tell keys apart later.
          </p>
        )}
      </div>
      <Button type="submit" className="h-10 w-full" disabled={busy}>
        {busy ? (
          <Loader2 data-icon="inline-start" className="motion-safe:animate-spin" />
        ) : (
          <KeyRound data-icon="inline-start" />
        )}
        {busy ? "Waiting for your key…" : submitLabel}
      </Button>
    </form>
  );
}
