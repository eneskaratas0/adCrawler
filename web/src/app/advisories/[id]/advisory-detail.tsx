"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, ExternalLink } from "lucide-react";
import { type ReactNode, useState } from "react";

import { ButtonLink } from "@/components/button-link";
import { CveBadges } from "@/components/advisory-table";
import { ErrorAlert, RowsSkeleton } from "@/components/query-state";
import { SourceLabel } from "@/components/source-label";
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
      <ButtonLink variant="ghost" size="sm" href="/">
        <ArrowLeft data-icon="inline-start" />
        All advisories
      </ButtonLink>

      {error ? (
        <ErrorAlert error={error} notFound={`There is no advisory with id ${id}.`} />
      ) : isPending ? (
        <RowsSkeleton rows={4} />
      ) : (
        <article className="space-y-5">
          <header className="space-y-3 rounded-lg border bg-card p-5 shadow-xs">
            <div className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
              <SourceLabel slug={data.source.slug} name={data.source.name} />
              {data.category && <Badge variant="outline">{data.category}</Badge>}
              {data.advisory_code && (
                <Badge variant="outline" className="font-mono">
                  {data.advisory_code}
                </Badge>
              )}
            </div>
            <h1 className="text-2xl font-semibold tracking-tight text-balance">{data.title}</h1>
            <ButtonLink size="sm" href={data.link} target="_blank" rel="noopener noreferrer">
              Read at {data.source.name}
              <ExternalLink data-icon="inline-end" />
            </ButtonLink>
          </header>

          <div className="grid grid-cols-1 items-start gap-5 lg:grid-cols-[minmax(0,1fr)_18rem]">
            <section className="space-y-2 rounded-lg border bg-card p-5 shadow-xs">
              <h2 className="text-xs font-medium tracking-wide text-muted-foreground uppercase">
                Summary
              </h2>
              {data.summary ? (
                <p className="max-w-prose text-sm leading-relaxed whitespace-pre-line">
                  {plainText(data.summary)}
                </p>
              ) : (
                <p className="text-sm text-muted-foreground">The feed gave no summary.</p>
              )}
            </section>

            <aside className="space-y-5 rounded-lg border bg-card p-5 shadow-xs">
              <section className="space-y-2">
                <h2 className="text-xs font-medium tracking-wide text-muted-foreground uppercase">
                  CVEs <span className="tabular-nums">({data.cves.length})</span>
                </h2>
                <CveList cves={data.cves} />
              </section>
              <Separator />
              <dl className="space-y-3 text-sm">
                <Fact label="Published">{localDateTime(data.published_at)}</Fact>
                <Fact label="First seen by crawler">{localDateTime(data.first_seen)}</Fact>
                <Fact label="Last seen in feed">{localDateTime(data.last_seen)}</Fact>
              </dl>
            </aside>
          </div>
        </article>
      )}
    </div>
  );
}

// Bazı advisory'ler binlerce CVE listeler; hepsini birden çizmek sayfayı ağırlaştırır.
const CVE_PREVIEW = 60;

function CveList({ cves }: { cves: string[] }) {
  const [expanded, setExpanded] = useState(false);
  const shown = expanded ? cves : cves.slice(0, CVE_PREVIEW);
  return (
    <div className="space-y-2">
      <CveBadges cves={shown} limit={Infinity} />
      {cves.length > CVE_PREVIEW && (
        <Button variant="link" size="xs" className="px-0" onClick={() => setExpanded((e) => !e)}>
          {expanded
            ? "Show fewer"
            : `Show all ${cves.length.toLocaleString("en-GB")} CVEs`}
        </Button>
      )}
    </div>
  );
}

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="space-y-0.5">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="font-medium tabular-nums">{children}</dd>
    </div>
  );
}
