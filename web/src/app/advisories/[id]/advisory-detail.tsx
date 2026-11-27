"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, ExternalLink } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

import { CveBadges } from "@/components/advisory-table";
import { ErrorAlert, RowsSkeleton } from "@/components/query-state";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Separator } from "@/components/ui/separator";
import { advisoryQuery } from "@/lib/api";
import { localDateTime } from "@/lib/format";

/** Feed özetleri HTML içerebilir; HTML olarak basılmaz, düz metne çevrilir (XSS yok). */
function plainText(html: string): string {
  if (typeof DOMParser === "undefined") return html;
  const doc = new DOMParser().parseFromString(html, "text/html");
  return (doc.body.textContent ?? "").replace(/\n{3,}/g, "\n\n").trim();
}

export function AdvisoryDetailView({ id }: { id: string }) {
  const { data, error, isPending } = useQuery(advisoryQuery(id));

  return (
    <div className="space-y-6">
      <Button variant="ghost" size="sm" render={<Link href="/" />} nativeButton={false}>
        <ArrowLeft data-icon="inline-start" />
        All advisories
      </Button>

      {error ? (
        <ErrorAlert error={error} notFound={`There is no advisory with id ${id}.`} />
      ) : isPending ? (
        <RowsSkeleton rows={4} />
      ) : (
        <article className="space-y-6">
          <header className="space-y-3">
            <div className="flex flex-wrap items-center gap-2">
              <Badge variant="secondary">{data.source.name}</Badge>
              {data.category && <Badge variant="outline">{data.category}</Badge>}
              {data.advisory_code && (
                <Badge variant="outline" className="font-mono">
                  {data.advisory_code}
                </Badge>
              )}
            </div>
            <h1 className="text-2xl font-semibold tracking-tight text-balance">{data.title}</h1>
            <Button
              variant="outline"
              size="sm"
              render={<a href={data.link} target="_blank" rel="noopener noreferrer" />}
              nativeButton={false}
            >
              Read at {data.source.name}
              <ExternalLink data-icon="inline-end" />
            </Button>
          </header>

          <dl className="grid gap-4 text-sm sm:grid-cols-3">
            <Fact label="Published">{localDateTime(data.published_at)}</Fact>
            <Fact label="First seen by crawler">{localDateTime(data.first_seen)}</Fact>
            <Fact label="Last seen in feed">{localDateTime(data.last_seen)}</Fact>
          </dl>

          <Separator />

          <section className="space-y-2">
            <h2 className="text-sm font-medium">CVEs ({data.cves.length})</h2>
            <CveBadges cves={data.cves} limit={Infinity} />
          </section>

          <section className="space-y-2">
            <h2 className="text-sm font-medium">Summary</h2>
            {data.summary ? (
              <p className="max-w-prose text-sm leading-relaxed whitespace-pre-line text-muted-foreground">
                {plainText(data.summary)}
              </p>
            ) : (
              <p className="text-sm text-muted-foreground">The feed gave no summary.</p>
            )}
          </section>
        </article>
      )}
    </div>
  );
}

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="space-y-1">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="font-medium">{children}</dd>
    </div>
  );
}
