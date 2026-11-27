// Arayüz metni İngilizce; tarih/sayı biçimi de buna sabitlenir, yoksa tarayıcı diline göre
// "5 gün önce" gibi karışık bir ekran çıkar. en-GB: gün-ay-yıl ve 24 saat.
export const LOCALE = "en-GB";

// Tarih gösterimi. Liste ve filtre, kaynağın bildirdiği takvim gününü kullanır
// (published_at'in ilk 10 karakteri) — API'deki from/to filtresiyle aynı kural.

export function sourceDay(iso: string | null): string {
  return iso ? iso.slice(0, 10) : "—";
}

const dateTime = new Intl.DateTimeFormat(LOCALE, {
  dateStyle: "medium",
  timeStyle: "short",
});

/** Kullanıcının yerel saatinde; ofsetsiz değerler UTC kabul edilir (crawler ile aynı). */
export function localDateTime(iso: string | null): string {
  if (!iso) return "—";
  const date = parseUtc(iso);
  return Number.isNaN(date.getTime()) ? iso : dateTime.format(date);
}

const relative = new Intl.RelativeTimeFormat(LOCALE, { numeric: "auto" });

const UNITS: [Intl.RelativeTimeFormatUnit, number][] = [
  ["day", 86_400],
  ["hour", 3_600],
  ["minute", 60],
];

export function timeAgo(iso: string | null, now = Date.now()): string {
  if (!iso) return "never";
  const seconds = (parseUtc(iso).getTime() - now) / 1000;
  if (Number.isNaN(seconds)) return iso;
  for (const [unit, size] of UNITS) {
    if (Math.abs(seconds) >= size) return relative.format(Math.round(seconds / size), unit);
  }
  return "just now";
}

const number = new Intl.NumberFormat(LOCALE);

export function formatNumber(value: number): string {
  return number.format(value);
}

const clock = new Intl.DateTimeFormat(LOCALE, { timeStyle: "medium" });

export function formatClock(epochMs: number): string {
  return clock.format(epochMs);
}

function parseUtc(iso: string): Date {
  const hasZone = /(Z|[+-]\d{2}:?\d{2})$/.test(iso);
  return new Date(hasZone || iso.length <= 10 ? iso : `${iso}Z`);
}
