import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

let orgTz = "Asia/Kolkata";
export const setOrgTimezone = (tz?: string | null) => {
  if (tz) orgTz = tz;
};
export const getOrgTimezone = () => orgTz;

/** All timestamps arrive in UTC and are displayed in the organization's configured time zone. */
export function fmtDateTime(v?: string | null, opts: Intl.DateTimeFormatOptions = {}) {
  if (!v) return "—";
  return new Intl.DateTimeFormat("en-IN", {
    dateStyle: "medium",
    timeStyle: "short",
    timeZone: orgTz,
    ...opts,
  }).format(new Date(v));
}

export function fmtDate(v?: string | null) {
  if (!v) return "—";
  // Plain dates (YYYY-MM-DD) are calendar dates, not instants.
  if (/^\d{4}-\d{2}-\d{2}$/.test(v)) {
    const [y, m, d] = v.split("-").map(Number);
    return new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeZone: "UTC" }).format(new Date(Date.UTC(y, m - 1, d)));
  }
  return new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeZone: orgTz }).format(new Date(v));
}

export function fmtTime(v?: string | null) {
  if (!v) return "—";
  return new Intl.DateTimeFormat("en-IN", { timeStyle: "short", timeZone: orgTz }).format(new Date(v));
}

export function fmtDuration(ms: number) {
  const s = Math.max(0, Math.floor(ms / 1000));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = s % 60;
  const pad = (n: number) => String(n).padStart(2, "0");
  return h > 0 ? `${h}:${pad(m)}:${pad(sec)}` : `${pad(m)}:${pad(sec)}`;
}

export const pct = (v?: number | null, digits = 1) => (v === null || v === undefined ? "—" : `${v.toFixed(digits)}%`);
export const titleCase = (s?: string | null) =>
  (s ?? "").replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());

export const PROFICIENCY = ["", "Beginner", "Basic", "Intermediate", "Advanced", "Expert"];
export const RATING_LABELS = [
  "",
  "Needs Significant Improvement",
  "Below Expectations",
  "Meets Expectations",
  "Exceeds Expectations",
  "Outstanding",
];

export function currentMonth() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
}

/** Convert an <input type="datetime-local"> value (org local time) to an ISO string with offset. */
export function localInputToIso(v: string): string {
  // Interpret the wall-clock value in the org time zone.
  const [date, time] = v.split("T");
  const [y, mo, d] = date.split("-").map(Number);
  const [h, mi] = time.split(":").map(Number);
  const guess = Date.UTC(y, mo - 1, d, h, mi);
  const offset = tzOffsetMs(guess);
  return new Date(guess - offset).toISOString();
}

function tzOffsetMs(utcMs: number) {
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone: orgTz, hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit",
  }).formatToParts(new Date(utcMs));
  const g = (t: string) => Number(parts.find((p) => p.type === t)?.value);
  return Date.UTC(g("year"), g("month") - 1, g("day"), g("hour"), g("minute"), g("second")) - utcMs;
}

/** One id per create attempt: sending the same one twice (a double click, a retry) never creates a second item. */
export const newRequestKey = () => globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(36).slice(2)}`;
