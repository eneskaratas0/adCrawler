"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, Search, SearchX, X } from "lucide-react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";

import { AdvisoryTable } from "@/components/advisory-table";
import { SourceLabel } from "@/components/source-label";
import { ErrorAlert, RowsSkeleton } from "@/components/query-state";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { type AdvisoryFilters, advisoriesQuery, healthQuery, PAGE_SIZE } from "@/lib/api";
import { formatNumber } from "@/lib/format";

const ALL_SOURCES = "__all__";
const DATE = /^\d{4}-\d{2}-\d{2}$/;

// Filtreler URL'de tutulur: arama paylaşılabilir/yer imi yapılabilir, geri tuşu çalışır.
function readFilters(params: URLSearchParams): AdvisoryFilters {
  const page = Number.parseInt(params.get("page") ?? "1", 10);
  const date = (key: string) => {
    const value = params.get(key) ?? "";
    return DATE.test(value) ? value : "";
  };
  return {
    q: params.get("q") ?? "",
    source: params.get("source") ?? "",
    from: date("from"),
    to: date("to"),
    sort: params.get("sort") === "relevance" ? "relevance" : "newest",
    page: Number.isFinite(page) && page > 0 ? page : 1,
  };
}

export function AdvisoryBrowser() {
  const searchParams = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const filters = useMemo(() => readFilters(new URLSearchParams(searchParams)), [searchParams]);

  // En güncel filtreler. Gecikmeli arama ve art arda tıklamalar render'daki `filters`'ı
  // kullanırsa eskiyi geri yazar (ör. yazıp 300 ms içinde kaynak seçince kaynak kaybolurdu).
  // URL güncellemesi asenkron olduğundan update() ref'i hemen kendisi de günceller.
  const latest = useRef(filters);
  useLayoutEffect(() => {
    latest.current = filters;
  }, [filters]);

  // Sayfa, kaynak, tarih, sıralama: geçmişe eklenir (geri tuşu bir önceki görünüme döner).
  // Yazarak arama: her duraksama ayrı bir geçmiş adımı olmasın diye yerinde değiştirilir.
  function update(changes: Partial<AdvisoryFilters>, mode: "push" | "replace" = "push") {
    const next = { ...latest.current, page: 1, ...changes };
    latest.current = next;
    const params = new URLSearchParams();
    if (next.q) params.set("q", next.q);
    if (next.source) params.set("source", next.source);
    if (next.from) params.set("from", next.from);
    if (next.to) params.set("to", next.to);
    if (next.sort === "relevance") params.set("sort", "relevance");
    if (next.page > 1) params.set("page", String(next.page));
    const query = params.toString();
    router[mode](query ? `${pathname}?${query}` : pathname, { scroll: false });
  }

  // Yazarken URL'i her tuşta değil, kısa bir duraksamadan sonra güncelle.
  const [draft, setDraft] = useState(filters.q);
  // Kutunun kendi gönderdiği, URL'e henüz yansımamış arama. URL'deki q bu değere
  // ulaştığında kutuya geri yazılmaz: kullanıcı bu arada yazmaya devam etmiş olabilir ve
  // geri yazmak yeni harfleri silerdi ("exch" + duraksama + "ange" -> "exche").
  const [sentQ, setSentQ] = useState<string | null>(null);
  const [lastUrlQ, setLastUrlQ] = useState(filters.q);
  if (filters.q !== lastUrlQ) {
    setLastUrlQ(filters.q);
    if (filters.q === sentQ) {
      setSentQ(null); // kendi aramamız geldi; sonraki geri/ileri yine eşitlensin
    } else {
      // URL dışarıdan değişti (geri/ileri, Temizle): kutuyu eşitle.
      setDraft(filters.q);
    }
  }
  useEffect(() => {
    const q = draft.trim();
    if (q === latest.current.q) return;
    const timer = setTimeout(() => {
      if (q === latest.current.q) return;
      setSentQ(q);
      update({ q }, "replace");
    }, 300);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- yalnızca yazılan metne tepki ver
  }, [draft]);

  const { data, error, isPending, isPlaceholderData } = useQuery({
    ...advisoriesQuery(filters),
    placeholderData: keepPreviousData,
  });
  const sources = useQuery(healthQuery());
  const sourceItems = useMemo(
    () => ({
      [ALL_SOURCES]: "All sources",
      ...Object.fromEntries((sources.data ?? []).map((s) => [s.slug, s.name])),
    }),
    [sources.data],
  );

  const hasFilters = Boolean(filters.q || filters.source || filters.from || filters.to);
  const pageCount = data ? Math.max(1, Math.ceil(data.total / PAGE_SIZE)) : 1;
  const first = data && data.total > 0 ? data.offset + 1 : 0;
  const last = data ? data.offset + data.items.length : 0;
  // Eski yer imi ya da daralan sonuçlardan sonra geri tuşu: sayfa son sayfanın ötesinde.
  const pastEnd = Boolean(data && data.items.length === 0 && data.total > 0);

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 rounded-lg border bg-card p-3 shadow-xs lg:grid-cols-[minmax(0,1fr)_13rem_9.5rem_9.5rem_auto]">
        <div className="col-span-2 space-y-1.5 lg:col-span-1">
          <Label htmlFor="q">Search</Label>
          <div className="relative">
            <Search
              className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground"
              aria-hidden
            />
            <Input
              id="q"
              type="search"
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              placeholder="Title or summary, e.g. exchange, fortios, vulnérabilité"
              className="pl-8"
              maxLength={200}
              autoComplete="off"
            />
          </div>
        </div>
        <div className="col-span-2 space-y-1.5 sm:col-span-1">
          <Label>Source</Label>
          <Select
            items={sourceItems}
            value={filters.source || ALL_SOURCES}
            onValueChange={(value) =>
              update({ source: value && value !== ALL_SOURCES ? String(value) : "" })
            }
          >
            <SelectTrigger className="w-full" aria-label="Source">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {Object.entries(sourceItems).map(([value, label]) => (
                <SelectItem key={value} value={value}>
                  {value === ALL_SOURCES ? label : <SourceLabel slug={value} name={label} />}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="from">From</Label>
          <Input
            id="from"
            type="date"
            value={filters.from}
            max={filters.to || undefined}
            onChange={(e) => update({ from: e.target.value })}
          />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="to">To</Label>
          <Input
            id="to"
            type="date"
            value={filters.to}
            min={filters.from || undefined}
            onChange={(e) => update({ to: e.target.value })}
          />
        </div>
        <div className="flex items-end sm:col-span-1">
          <Button
            variant="ghost"
            disabled={!hasFilters}
            onClick={() => {
              setDraft("");
              update({ q: "", source: "", from: "", to: "", sort: "newest" });
            }}
          >
            <X data-icon="inline-start" />
            Clear
          </Button>
        </div>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 text-sm text-muted-foreground">
        <p aria-live="polite">
          {data
            ? data.total === 0
              ? "No advisories match."
              : pastEnd
                ? `Page ${formatNumber(filters.page)} is past the last page (${formatNumber(pageCount)}).`
                : `${formatNumber(first)}–${formatNumber(last)} of ${formatNumber(data.total)}`
            : " "}
        </p>
        {filters.q && (
          <div className="flex items-center gap-1" role="group" aria-label="Sort">
            <Button
              size="sm"
              variant={filters.sort === "newest" ? "secondary" : "ghost"}
              aria-pressed={filters.sort === "newest"}
              onClick={() => update({ sort: "newest" })}
            >
              Newest
            </Button>
            <Button
              size="sm"
              variant={filters.sort === "relevance" ? "secondary" : "ghost"}
              aria-pressed={filters.sort === "relevance"}
              onClick={() => update({ sort: "relevance" })}
            >
              Best match
            </Button>
          </div>
        )}
      </div>

      {error ? (
        <ErrorAlert error={error} />
      ) : isPending ? (
        <RowsSkeleton />
      ) : (
        <div className={isPlaceholderData ? "opacity-60 transition-opacity" : undefined}>
          {data.items.length > 0 && <AdvisoryTable advisories={data.items} query={filters.q} />}
          {data.total === 0 && (
            <div className="flex flex-col items-center gap-2 rounded-lg border border-dashed bg-card px-6 py-12 text-center">
              <SearchX className="size-8 text-muted-foreground" aria-hidden />
              <p className="font-medium">No advisories match these filters</p>
              <p className="max-w-sm text-sm text-muted-foreground">
                Search matches whole words or word starts in titles and summaries, ignoring
                accents. Try fewer words or a wider date range.
              </p>
            </div>
          )}
          {pastEnd && (
            <Button variant="outline" onClick={() => update({ page: pageCount })}>
              Go to last page
            </Button>
          )}
        </div>
      )}

      {data && data.total > PAGE_SIZE && !pastEnd && (
        <div className="flex items-center justify-end gap-2">
          <span className="text-sm text-muted-foreground">
            Page {filters.page} of {pageCount}
          </span>
          <Button
            variant="outline"
            size="icon-sm"
            disabled={filters.page <= 1}
            onClick={() => update({ page: filters.page - 1 })}
            aria-label="Previous page"
          >
            <ChevronLeft />
          </Button>
          <Button
            variant="outline"
            size="icon-sm"
            disabled={filters.page >= pageCount}
            onClick={() => update({ page: filters.page + 1 })}
            aria-label="Next page"
          >
            <ChevronRight />
          </Button>
        </div>
      )}
    </div>
  );
}
