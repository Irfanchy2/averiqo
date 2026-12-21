const cache = new Map<string, Intl.DateTimeFormat>();

function fmt(tz: string, opts: Intl.DateTimeFormatOptions) {
  const key = tz + JSON.stringify(opts);
  let f = cache.get(key);
  if (!f) {
    f = new Intl.DateTimeFormat("en-GB", { timeZone: tz, hourCycle: "h23", ...opts });
    cache.set(key, f);
  }
  return f;
}

export function fmtDateTime(iso: string | null | undefined, tz = "UTC", seconds = false) {
  if (!iso) return "—";
  return fmt(tz, {
    year: "numeric",
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    ...(seconds ? { second: "2-digit" } : {}),
  }).format(new Date(iso));
}

export function fmtTime(iso: string | Date | null | undefined, tz = "UTC", seconds = false) {
  if (!iso) return "—";
  return fmt(tz, { hour: "2-digit", minute: "2-digit", ...(seconds ? { second: "2-digit" } : {}) }).format(
    typeof iso === "string" ? new Date(iso) : iso,
  );
}

export function fmtDate(iso: string | null | undefined, tz = "UTC") {
  if (!iso) return "—";
  return fmt(tz, { year: "numeric", month: "short", day: "2-digit" }).format(new Date(iso));
}

export function fmtNum(value: number | null | undefined, digits = 2) {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  return value.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

/** Decimal strings from the API ("0.0100000000") without trailing zeros. */
export function fmtDecimal(value: string | number | null | undefined) {
  if (value === null || value === undefined || value === "") return "—";
  const n = Number(value);
  return Number.isFinite(n) ? n.toLocaleString("en-US", { maximumFractionDigits: 10 }) : String(value);
}

export function fmtSigned(value: number | null | undefined, digits = 2) {
  if (value === null || value === undefined) return "—";
  return `${value > 0 ? "+" : ""}${fmtNum(value, digits)}`;
}

export function fmtAge(seconds: number | null | undefined) {
  if (seconds === null || seconds === undefined) return "—";
  if (seconds < 90) return `${Math.round(seconds)}s`;
  if (seconds < 5400) return `${Math.round(seconds / 60)}m`;
  if (seconds < 172800) return `${Math.round(seconds / 3600)}h`;
  return `${Math.round(seconds / 86400)}d`;
}

export function tzOffsetLabel(tz: string, at = new Date()) {
  const part = new Intl.DateTimeFormat("en-US", { timeZone: tz, timeZoneName: "shortOffset" })
    .formatToParts(at)
    .find((p) => p.type === "timeZoneName");
  return part?.value ?? tz;
}

export const MODE_LABEL: Record<string, string> = {
  analysis: "Analysis",
  paper: "Paper",
  demo_autonomous: "Demo autonomous",
  live_autonomous: "Live autonomous",
};
