import { ExternalLink } from "lucide-react";
import Link from "next/link";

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

/** Advisory listesi: liste ekranı ve CVE sonuçları aynı tabloyu kullanır. */
export function AdvisoryTable({
  advisories,
  highlightCve,
}: {
  advisories: Advisory[];
  highlightCve?: string;
}) {
  return (
    <Table className="table-fixed">
      <TableHeader>
        <TableRow>
          <TableHead className="w-28">Published</TableHead>
          <TableHead className="hidden w-40 md:table-cell">Source</TableHead>
          <TableHead>Title</TableHead>
          <TableHead className="hidden w-56 lg:table-cell">CVEs</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {advisories.map((advisory) => (
          <TableRow key={advisory.id}>
            <TableCell
              className="align-top font-mono text-xs text-muted-foreground tabular-nums"
              title={advisory.published_at ?? undefined}
            >
              {sourceDay(advisory.published_at)}
            </TableCell>
            <TableCell className="hidden align-top text-muted-foreground md:table-cell">
              <span className="line-clamp-2 whitespace-normal">{advisory.source.name}</span>
            </TableCell>
            <TableCell className="align-top whitespace-normal">
              <div className="flex items-start gap-2">
                <Link
                  href={`/advisories/${advisory.id}`}
                  className="font-medium hover:underline"
                >
                  {advisory.title}
                </Link>
                <a
                  href={advisory.link}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="mt-0.5 text-muted-foreground hover:text-foreground"
                  aria-label={`Open the original advisory at ${advisory.source.name}`}
                >
                  <ExternalLink className="size-3.5" aria-hidden />
                </a>
              </div>
              <div className="mt-1 text-xs text-muted-foreground md:hidden">
                {advisory.source.name}
              </div>
            </TableCell>
            <TableCell className="hidden align-top lg:table-cell">
              <CveBadges cves={advisory.cves} highlight={highlightCve} />
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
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
          className="font-mono"
          render={<Link href={`/cves/${cve}`} />}
        >
          {cve}
        </Badge>
      ))}
      {cves.length > shown.length && (
        <span className="text-xs text-muted-foreground">+{cves.length - shown.length}</span>
      )}
    </div>
  );
}
