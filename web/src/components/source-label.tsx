import { sourceColor } from "@/lib/sources";
import { cn } from "@/lib/utils";

/** Renk noktası + kaynak adı. Renk ikincil ipucudur; kimliği her zaman ad taşır. */
export function SourceLabel({
  slug,
  name,
  className,
}: {
  slug: string;
  name: string;
  className?: string;
}) {
  return (
    <span className={cn("inline-flex min-w-0 items-center gap-1.5", className)}>
      <span
        aria-hidden
        className="size-2 shrink-0 rounded-full"
        style={{ backgroundColor: sourceColor(slug) }}
      />
      <span className="min-w-0">{name}</span>
    </span>
  );
}
