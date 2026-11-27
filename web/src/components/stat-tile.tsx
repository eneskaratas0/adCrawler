import type { LucideIcon } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";

/** Tek bir başlık rakamı: grafik yerine sayı (dataviz: "bazen cevap grafik değildir"). */
export function StatTile({
  label,
  value,
  detail,
  icon: Icon,
  iconClassName,
  href,
}: {
  label: string;
  value: ReactNode;
  detail?: ReactNode;
  icon: LucideIcon;
  iconClassName?: string;
  href?: string;
}) {
  const body = (
    <>
      <div className="flex items-center justify-between gap-2 text-xs font-medium text-muted-foreground">
        <span className="truncate">{label}</span>
        <Icon className={cn("size-4 shrink-0", iconClassName)} aria-hidden />
      </div>
      <div className="mt-1 text-lg leading-tight font-semibold tracking-tight tabular-nums sm:mt-1.5 sm:text-2xl">
        {value}
      </div>
      {/* Telefonda yalnızca başlık rakamı: liste ilk ekranda görünsün. */}
      {detail && (
        <div className="mt-0.5 hidden truncate text-xs text-muted-foreground sm:block">{detail}</div>
      )}
    </>
  );
  const className =
    "block min-w-0 rounded-lg border bg-card px-3 py-2.5 text-card-foreground shadow-xs transition-colors sm:px-4 sm:py-3";
  return href ? (
    <Link href={href} className={cn(className, "hover:border-primary/40 hover:bg-accent/40")}>
      {body}
    </Link>
  ) : (
    <div className={className}>{body}</div>
  );
}

export function StatTileSkeleton() {
  return <Skeleton className="h-[62px] rounded-lg sm:h-[84px]" />;
}
