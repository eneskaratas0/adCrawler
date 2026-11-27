"use client";

import Link from "next/link";
import { useEffect } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useRecentCves } from "@/lib/recent-cves";

export function RecentCves() {
  const { ids, clear } = useRecentCves();

  useEffect(() => {
    void useRecentCves.persist.rehydrate();
  }, []);

  if (ids.length === 0) return null;

  return (
    <section className="space-y-2">
      <div className="flex items-center gap-2">
        <h2 className="text-sm font-medium">Recent lookups</h2>
        <Button variant="link" size="xs" onClick={clear}>
          Clear
        </Button>
      </div>
      <div className="flex flex-wrap gap-1.5">
        {ids.map((id) => (
          <Badge key={id} variant="outline" className="font-mono" render={<Link href={`/cves/${id}`} />}>
            {id}
          </Badge>
        ))}
      </div>
    </section>
  );
}
