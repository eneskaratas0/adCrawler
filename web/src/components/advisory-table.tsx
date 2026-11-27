import { ExternalLink } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { Highlight } from "@/components/highlight";
import { SourceLabel } from "@/components/source-label";
import { Badge } from "@/components/ui/badge";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import type { Advisory } from "@/lib/api";
import { sourceDay } from "@/lib/format";

const MAX_CVES = 3;
// Crawler'ın son bir günde ilk kez gördüğü kayıtlar "New" olarak işaretlenir.
const NEW_WINDOW_MS = 24 * 60 * 60 * 1000;

/** Advisory listesi: liste ekranı ve CVE sonuçları aynı tabloyu kullanır. */
export function AdvisoryTable({
  advisories,
  highlightCve,
  query = "",
}: {
  advisories: Advisory[];
  highlightCve?: string;
  query?: string;
}) {
  // "Şimdi" bir kez, bağlanırken okunur: her yeniden render'da değişmesin.
  const [now] = useState(() => Date.now());
  return (
    <div className="overflow-hidden rounded-lg border bg-card shadow-xs">
      <Table className="table-fixed">
        <TableHeader className="bg-muted/50">
          <TableRow className="hover:bg-transparent">
            <TableHead className="w-28 pl-4 text-xs font-medium tracking-wide text-muted-foreground uppercase">
              Published
            </TableHead>
            <TableHead className="hidden w-44 text-xs font-medium tracking-wide text-muted-foreground uppercase md:table-cell">
              Source
            </TableHead>
            <TableHead className="text-xs font-medium tracking-wide text-muted-foreground uppercase">
              Title
            </TableHead>
            <TableHead className="hidden w-56 pr-4 text-xs font-medium tracking-wide text-muted-foreground uppercase lg:table-cell">
              CVEs
            </TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {advisories.map((advisory) => {
            const isNew = now - Date.parse(advisory.first_seen) < NEW_WINDOW_MS;
            return (
              <TableRow key={advisory.id} className="group">
                <TableCell
                  className="pl-4 align-top font-mono text-xs text-muted-foreground tabular-nums"
                  title={advisory.published_at ?? undefined}
                >
                  {sourceDay(advisory.published_at)}
                </TableCell>
                <TableCell className="hidden align-top text-sm text-muted-foreground md:table-cell">
                  <SourceLabel
                    slug={advisory.source.slug}
                    name={advisory.source.name}
                    className="whitespace-normal"
                  />
                </TableCell>
                <TableCell className="align-top whitespace-normal">
                  <div className="flex items-start gap-2">
                    <Link
                      href={`/advisories/${advisory.id}`}
                      className="font-medium underline-offset-4 hover:text-primary hover:underline"
                    >
                      <Highlight text={advisory.title} query={query} />
                    </Link>
                    {isNew && (
                      <Badge className="mt-0.5 h-4 bg-primary/12 px-1.5 text-[10px] font-semibold tracking-wide text-primary uppercase">
                        New
                      </Badge>
                    )}
                    <a
                      href={advisory.link}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="mt-0.5 ml-auto shrink-0 rounded-sm text-muted-foreground opacity-60 transition-opacity group-hover:opacity-100 hover:text-foreground focus-visible:opacity-100"
                      aria-label={`Open the original advisory at ${advisory.source.name}`}
                    >
                      <ExternalLink className="size-3.5" aria-hidden />
                    </a>
                  </div>
                  <SourceLabel
                    slug={advisory.source.slug}
                    name={advisory.source.name}
                    className="mt-1 text-xs text-muted-foreground md:hidden"
                  />
                </TableCell>
                <TableCell className="hidden pr-4 align-top lg:table-cell">
                  <CveBadges cves={advisory.cves} highlight={highlightCve} />
                </TableCell>
              </TableRow>
            );
          })}
        </TableBody>
      </Table>
    </div>
  );
}

export function CveBadges({
  cves,
  highlight,
  limit = MAX_CVES,
}: {
  cves: string[];
  highlight?: string;
  limit?: number;
}) {
  if (cves.length === 0) return <span className="text-xs text-muted-foreground">—</span>;
  // Aranan CVE her zaman görünsün.
  const ordered = highlight
    ? [...cves].sort((a, b) => Number(b === highlight) - Number(a === highlight))
    : cves;
  const shown = ordered.slice(0, limit);
  return (
    <div className="flex flex-wrap gap-1">
      {shown.map((cve) => (
        <Badge
          key={cve}
          variant={cve === highlight ? "default" : "outline"}
          className="font-mono text-[11px] hover:border-primary/50 hover:text-primary"
          // Bir advisory binlerce CVE taşıyabilir (CERT-FR Linux çekirdeği: 4000+); her
          // rozet görünür olunca sayfasını önceden yüklemesin.
          render={<Link href={`/cves/${cve}`} prefetch={false} />}
        >
          {cve}
        </Badge>
      ))}
      {cves.length > shown.length && (
        <span className="self-center text-xs text-muted-foreground">
          +{cves.length - shown.length}
        </span>
      )}
    </div>
  );
}
