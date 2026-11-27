"use client";

import { ExternalLink } from "lucide-react";
import { Fragment, type ReactNode, useMemo } from "react";

/**
 * Feed özetini yapısıyla (paragraf, liste, başlık, tablo, bağlantı) gösterir.
 *
 * Özet HTML'i asla HTML olarak basılmaz (dangerouslySetInnerHTML yok): DOMParser ile
 * ayrıştırılır, yalnızca izin listesindeki etiketler React öğelerine çevrilir, öznitelikler
 * atılır. Bağlantılar yalnızca http(s) ise korunur. Script/stil/görsel/form gibi öğeler
 * içerikleriyle birlikte düşer; bilinmeyen etiketlerin yalnızca metni kalır.
 */

// İçeriğiyle birlikte atılanlar: çalıştırılabilir, gömülü ya da izleme amaçlı öğeler.
const DROP = new Set([
  "script", "style", "noscript", "template", "iframe", "object", "embed", "img", "picture",
  "video", "audio", "svg", "math", "form", "input", "button", "select", "textarea", "head",
  "title", "meta", "link", "colgroup", "col",
]);

// Cisco satır sonlarını iki kez kaçırılmış gönderiyor ("&lt;br/&gt;"); ayrıştırınca ekranda
// "<br/>" yazısı kalıyordu. Yalnızca br çözülür: "EB2 &lt;=3.0" gibi gerçek metin korunur.
const ESCAPED_BR = /&lt;br\s*\/?&gt;/gi;
const HAS_TAG = /<\/?[a-z][a-z0-9]*[\s>/]/i;

const HEADING: Record<string, string> = {
  h1: "mt-5 text-base font-semibold",
  h2: "mt-5 text-base font-semibold",
  h3: "mt-4 text-sm font-semibold",
  h4: "mt-4 text-sm font-semibold",
  h5: "mt-3 text-sm font-medium",
  h6: "mt-3 text-xs font-medium tracking-wide text-muted-foreground uppercase",
};

function safeHref(href: string | null): string | null {
  if (!href) return null;
  try {
    const url = new URL(href);
    return url.protocol === "http:" || url.protocol === "https:" ? url.href : null;
  } catch {
    return null; // göreli ya da bozuk adres: yalnızca metin kalır
  }
}

function isBlank(el: Element): boolean {
  return !(el.textContent ?? "").trim() && !el.querySelector("br, hr, table");
}

function convert(node: Node, key: number): ReactNode {
  if (node.nodeType === Node.TEXT_NODE) return node.textContent;
  if (node.nodeType !== Node.ELEMENT_NODE) return null;

  const el = node as Element;
  const tag = el.tagName.toLowerCase();
  if (DROP.has(tag)) return null;

  const kids = () => Array.from(el.childNodes, (child, i) => convert(child, i));
  // Tablo yapısında boşluk metinleri geçersiz (React hidrasyon hatası); yalnızca alt öğeler.
  const rows = () => Array.from(el.children, (child, i) => convert(child, i));

  switch (tag) {
    case "br":
      return <br key={key} />;
    case "hr":
      return <hr key={key} className="my-4 border-border" />;
    case "p":
    case "div":
    case "section":
    case "article":
    case "blockquote":
      if (isBlank(el)) return null;
      return tag === "p" ? (
        <p key={key} className="my-2">
          {kids()}
        </p>
      ) : (
        <div key={key} className={tag === "blockquote" ? "my-2 border-l-2 pl-3" : undefined}>
          {kids()}
        </div>
      );
    case "h1":
    case "h2":
    case "h3":
    case "h4":
    case "h5":
    case "h6": {
      if (isBlank(el)) return null;
      // Sayfanın kendi başlık sırasını bozmamak için özet içi başlıklar h3'ten başlar.
      const Level = tag === "h1" || tag === "h2" ? "h3" : tag === "h3" || tag === "h4" ? "h4" : "h5";
      return (
        <Level key={key} className={HEADING[tag]}>
          {kids()}
        </Level>
      );
    }
    case "ul":
      return (
        <ul key={key} className="my-2 list-disc space-y-1 pl-5">
          {kids()}
        </ul>
      );
    case "ol":
      return (
        <ol key={key} className="my-2 list-decimal space-y-1 pl-5">
          {kids()}
        </ol>
      );
    case "li":
      return isBlank(el) ? null : <li key={key}>{kids()}</li>;
    case "strong":
    case "b":
      return (
        <strong key={key} className="font-semibold">
          {kids()}
        </strong>
      );
    case "em":
    case "i":
      return <em key={key}>{kids()}</em>;
    case "code":
      return (
        <code key={key} className="rounded bg-muted px-1 py-0.5 font-mono text-[0.85em]">
          {kids()}
        </code>
      );
    case "pre":
      return (
        <pre key={key} className="my-2 overflow-x-auto rounded bg-muted p-3 font-mono text-xs">
          {kids()}
        </pre>
      );
    case "a": {
      const raw = el.getAttribute("href");
      // Sayfa içi düğmeler ("Read More", "Expand All +") kaynak sitenin betiğine bağlı; atılır.
      if (raw === null || raw.startsWith("#") || /^javascript:/i.test(raw.trim())) return null;
      const href = safeHref(raw);
      if (!href) return <Fragment key={key}>{kids()}</Fragment>;
      return (
        <a
          key={key}
          href={href}
          target="_blank"
          rel="noopener noreferrer"
          className="break-words text-primary underline underline-offset-2 hover:no-underline"
        >
          {kids()}
          <ExternalLink aria-hidden className="ml-0.5 inline size-3 align-baseline" />
        </a>
      );
    }
    case "table":
      return (
        <div key={key} className="my-3 overflow-x-auto rounded-md border">
          <table className="w-full text-left text-xs">{rows()}</table>
        </div>
      );
    case "thead":
      return (
        <thead key={key} className="bg-muted/60">
          {rows()}
        </thead>
      );
    case "tbody":
      return <tbody key={key}>{rows()}</tbody>;
    case "tfoot":
      return <tfoot key={key}>{rows()}</tfoot>;
    case "tr":
      return (
        <tr key={key} className="border-b last:border-b-0">
          {rows()}
        </tr>
      );
    case "th":
    case "td": {
      const Cell = tag;
      const span = (name: string) => {
        const n = Number(el.getAttribute(name));
        return Number.isInteger(n) && n > 1 && n <= 50 ? n : undefined;
      };
      return (
        <Cell
          key={key}
          colSpan={span("colspan")}
          rowSpan={span("rowspan")}
          className={tag === "th" ? "px-3 py-2 font-medium" : "px-3 py-2 align-top"}
        >
          {kids()}
        </Cell>
      );
    }
    default:
      // span, u, font ve diğerleri: biçim atılır, metin kalır.
      return <Fragment key={key}>{kids()}</Fragment>;
  }
}

function render(summary: string): ReactNode {
  const source = summary.replace(ESCAPED_BR, "<br>");
  const doc = new DOMParser().parseFromString(source, "text/html");
  if (!HAS_TAG.test(source)) {
    // Düz metin özet (CERT-FR, JVN, MSRC'nin bir kısmı): varlıklar (&quot; vb.) çözülür,
    // boş satırla ayrılan bölümler paragraf olur.
    return (doc.body.textContent ?? "")
      .split(/\n\s*\n/)
      .map((part) => part.trim())
      .filter(Boolean)
      .map((part, i) => (
        <p key={i} className="my-2 whitespace-pre-line">
          {part}
        </p>
      ));
  }
  return Array.from(doc.body.childNodes, (child, i) => convert(child, i));
}

export function RichSummary({ summary }: { summary: string }) {
  const content = useMemo(
    () => (typeof DOMParser === "undefined" ? summary : render(summary)),
    [summary],
  );
  return (
    <div className="text-sm leading-relaxed break-words [&>:first-child]:mt-0 [&>:last-child]:mb-0">
      {content}
    </div>
  );
}
