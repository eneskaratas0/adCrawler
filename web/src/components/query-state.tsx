import { AlertCircle } from "lucide-react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError } from "@/lib/api";

/** API hatasını kullanıcıya anlaşılır biçimde gösterir. */
export function ErrorAlert({ error, notFound }: { error: unknown; notFound?: string }) {
  let title = "Something went wrong";
  let description = error instanceof Error ? error.message : String(error);

  if (error instanceof ApiError) {
    if (error.status === 404 && notFound) {
      title = "Not found";
      description = notFound;
    } else if (error.status === 0 || error.status >= 500) {
      title = "API unreachable";
      description =
        "The AdvCrawler API did not answer. Is it running? " +
        "uv run --group web uvicorn crawler.api:app --host 127.0.0.1 --port 8000";
    }
  }

  return (
    <Alert variant="destructive">
      <AlertCircle />
      <AlertTitle>{title}</AlertTitle>
      <AlertDescription className="break-words">{description}</AlertDescription>
    </Alert>
  );
}

export function RowsSkeleton({ rows = 8 }: { rows?: number }) {
  return (
    <div className="space-y-2" aria-busy="true" aria-label="Loading">
      {Array.from({ length: rows }, (_, i) => (
        <Skeleton key={i} className="h-10 w-full" />
      ))}
    </div>
  );
}
