// Kaynak -> renk slotu. Sıra crawler/sources.py'daki SOURCES sırasıdır ve SABİTTİR: renk
// kaynağa aittir, listedeki konumuna değil (filtre bir kaynağı gizleyince diğerleri
// yeniden boyanmaz). Yeni kaynak sona eklenir; 8. slot dolarsa yeni renk üretilmez,
// "diğer" grisine düşer (dataviz kuralı). Renkler globals.css'te --source-N.
const SOURCE_ORDER = [
  "cisa",
  "cert-eu",
  "cert-fr-avis",
  "cert-fr-alerte",
  "jvn",
  "msrc",
  "cisco",
] as const;

export function sourceColor(slug: string): string {
  const slot = SOURCE_ORDER.indexOf(slug as (typeof SOURCE_ORDER)[number]);
  return slot === -1 ? "var(--muted-foreground)" : `var(--source-${slot + 1})`;
}
