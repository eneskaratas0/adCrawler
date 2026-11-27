"use client";

import { Activity, Bug, ShieldAlert, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Suspense } from "react";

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
    <header className="border-b bg-background/80 backdrop-blur supports-backdrop-filter:bg-background/60">
      <div className="mx-auto flex h-14 w-full max-w-6xl items-center gap-4 px-4 sm:px-6">
        <Link href="/" className="font-semibold tracking-tight">
          AdvCrawler
        </Link>
        <nav className="flex items-center gap-1 overflow-x-auto text-sm">
          {/* usePathname istek verisidir; Suspense dışında prerender'ı bloklar. */}
          <Suspense fallback={<NavLinks pathname={null} />}>
            <ActiveNavLinks />
          </Suspense>
        </nav>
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
          "flex items-center gap-1.5 rounded-md px-2.5 py-1.5 whitespace-nowrap text-muted-foreground transition-colors hover:bg-muted hover:text-foreground",
          active && "bg-muted text-foreground",
        )}
      >
        <Icon className="size-4" aria-hidden />
        <span className="hidden sm:inline">{label}</span>
        <span className="sr-only sm:hidden">{label}</span>
      </Link>
    );
  });
}
