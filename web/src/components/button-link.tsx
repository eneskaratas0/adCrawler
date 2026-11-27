import type { VariantProps } from "class-variance-authority";
import Link from "next/link";
import type { ComponentProps } from "react";

import { buttonVariants } from "@/components/ui/button";
import { cn } from "@/lib/utils";

/**
 * Düğme görünümlü bağlantı. Base UI `Button`'ı `render={<Link/>}` ile kullanmak `<a>`'ya
 * role="button" ekliyor: ekran okuyucu bağlantıyı düğme diye okuyor ve "bağlantılar"
 * listesinde görünmüyor. Gezinme bir bağlantıdır; burada gerçek `<a>` kalır.
 */
export function ButtonLink({
  className,
  variant,
  size,
  ...props
}: ComponentProps<typeof Link> & VariantProps<typeof buttonVariants>) {
  return (
    <Link
      data-slot="button"
      className={cn(buttonVariants({ variant, size }), className)}
      {...props}
    />
  );
}
