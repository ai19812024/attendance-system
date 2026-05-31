/**
 * Locale-aware formatters. Default locale is the browser's, but every
 * caller can override (multi-school deployments often need it).
 */

export function formatNumber(n: number, locale?: string): string {
  return new Intl.NumberFormat(locale).format(n);
}

export function formatPercent(p: number, locale?: string): string {
  return new Intl.NumberFormat(locale, {
    style: "percent",
    maximumFractionDigits: 1,
  }).format(p);
}

export function formatDate(d: Date | string, locale?: string): string {
  const date = typeof d === "string" ? new Date(d) : d;
  return new Intl.DateTimeFormat(locale, {
    weekday: "short",
    day: "numeric",
    month: "short",
    year: "numeric",
  }).format(date);
}

/** "08:14:23" → unchanged; Date → "HH:MM:SS" */
export function formatTime(d: Date | string): string {
  if (typeof d === "string") return d;
  return d.toTimeString().slice(0, 8);
}
