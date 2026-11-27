import type { ReactNode } from "react";

/** Aksanları atar ve küçük harfe çevirir; FTS5'in `remove_diacritics` davranışına benzer. */
function fold(char: string): string {
  return char.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
}

/**
 * Arama kelimelerini başlıkta <mark> ile vurgular. API kelime başı (önek) eşleştirdiği için
 * burada da yalnızca kelime başındaki eşleşmeler işaretlenir; "exch" -> "Exchange".
 * Karşılaştırma aksansız yapılır: "vulnerabilites" -> "vulnérabilités".
 */
export function Highlight({ text, query }: { text: string; query: string }) {
  const terms = query
    .split(/\s+/)
    .map((t) => [...t].map(fold).join("").replace(/[^\p{L}\p{N}]/gu, ""))
    .filter(Boolean);
  if (terms.length === 0) return text;

  // Her karakterin katlanmış hâli; dizinler orijinal metinle bire bir eşleşir.
  const chars = [...text];
  const folded = chars.map(fold);
  const marked = new Array<boolean>(chars.length).fill(false);

  for (let i = 0; i < chars.length; i++) {
    const wordStart = i === 0 || !/[\p{L}\p{N}]/u.test(chars[i - 1]);
    if (!wordStart) continue;
    for (const term of terms) {
      let j = i;
      let k = 0;
      while (j < chars.length && k < term.length && folded[j] === term[k]) {
        j++;
        k++;
      }
      if (k === term.length) for (let m = i; m < j; m++) marked[m] = true;
    }
  }

  const parts: ReactNode[] = [];
  let start = 0;
  for (let i = 1; i <= chars.length; i++) {
    if (i === chars.length || marked[i] !== marked[start]) {
      const chunk = chars.slice(start, i).join("");
      parts.push(marked[start] ? <mark key={start}>{chunk}</mark> : chunk);
      start = i;
    }
  }
  return <>{parts}</>;
}
