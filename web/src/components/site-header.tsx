"use client";

import { Activity, Bug, ShieldAlert, ShieldCheck, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Suspense } from "react";

import { AuthStatus } from "@/components/auth-status";
import { cn } from "@/lib/utils";

const NAV: { href: string; label: string; icon: LucideIcon; match: (p: string) => boolean }[] = [
  {
    href: "/",
    label: "Advisories",
    icon: ShieldAlert,
    match: (p) => p === "/" || p.startsWith("/advisories"),
  },
  { href: "/cves", label: "CVE lookup", icon: Bug, match: (p) => p.startsWith("/cves") },
  { href: "/health", label: "Crawl health", icon: Activity, match: (p) => p === "/health" },
];

export function SiteHeader() {
  return (
    <header className="sticky top-0 z-30 border-b bg-card/85 backdrop-blur-md supports-backdrop-filter:bg-card/70">
      <div className="mx-auto flex h-14 w-full max-w-6xl items-center gap-6 px-4 sm:px-6">
        <Link
          href="/"
          className="flex shrink-0 items-center gap-2 rounded-md font-semibold tracking-tight"
        >
          <span className="grid size-7 place-items-center rounded-md bg-primary text-primary-foreground">
            <ShieldCheck className="size-4" aria-hidden />
          </span>
          <span>AdvCrawler</span>
        </Link>
        <nav className="-mb-px flex h-full items-stretch gap-1 overflow-x-auto text-sm">
          {/* usePathname istek verisidir; Suspense dışında prerender'ı bloklar. */}
          <Suspense fallback={<NavLinks pathname={null} />}>
            <ActiveNavLinks />
          </Suspense>
        </nav>
        <div className="ml-auto shrink-0">
          {/* TanStack Query anlık zamanı okur; Suspense prerender dışında tutar. */}
          <Suspense fallback={null}>
            <AuthStatus />
          </Suspense>
        </div>
      </div>
    </header>
  );
}

function ActiveNavLinks() {
  return <NavLinks pathname={usePathname()} />;
}

function NavLinks({ pathname }: { pathname: string | null }) {
  return NAV.map(({ href, label, icon: Icon, match }) => {
    const active = pathname !== null && match(pathname);
    return (
      <Link
        key={href}
        href={href}
        aria-current={active ? "page" : undefined}
        className={cn(
          "flex items-center gap-1.5 border-b-2 border-transparent px-2.5 whitespace-nowrap text-muted-foreground transition-colors hover:text-foreground",
          active && "border-primary font-medium text-foreground",
        )}
      >
        <Icon className={cn("size-4", active && "text-primary")} aria-hidden />
        <span className="hidden sm:inline">{label}</span>
        <span className="sr-only sm:hidden">{label}</span>
      </Link>
    );
  });
}
