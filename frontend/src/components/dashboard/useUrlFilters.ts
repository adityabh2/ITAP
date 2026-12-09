import { useCallback, useMemo } from "react";
import { useSearchParams } from "react-router-dom";

export type RangeKind = "all" | "week" | "month" | "quarter" | "custom";
export type DateRange = { start: string; end: string };

const ymd = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

/** Local calendar ranges: this week (Monday–Sunday), month or quarter; custom passes its dates through. */
export function rangeFor(kind: RangeKind, today: Date, custom?: Partial<DateRange>): DateRange {
  const y = today.getFullYear(), m = today.getMonth();
  if (kind === "week") {
    const offset = (today.getDay() + 6) % 7;
    const start = new Date(y, m, today.getDate() - offset);
    return { start: ymd(start), end: ymd(new Date(start.getFullYear(), start.getMonth(), start.getDate() + 6)) };
  }
  if (kind === "month") return { start: ymd(new Date(y, m, 1)), end: ymd(new Date(y, m + 1, 0)) };
  if (kind === "quarter") {
    const q = Math.floor(m / 3) * 3;
    return { start: ymd(new Date(y, q, 1)), end: ymd(new Date(y, q + 3, 0)) };
  }
  if (kind === "all") return { start: "", end: "" };
  return { start: custom?.start ?? "", end: custom?.end ?? "" };
}

export function parseFilters<K extends string>(sp: URLSearchParams, keys: readonly K[]): Partial<Record<K, string>> {
  const out: Partial<Record<K, string>> = {};
  for (const k of keys) {
    const v = sp.get(k);
    if (v) out[k] = v;
  }
  return out;
}

export function serializeFilters(sp: URLSearchParams, patch: Record<string, string | undefined | null>): URLSearchParams {
  const next = new URLSearchParams(sp);
  for (const [k, v] of Object.entries(patch)) {
    if (v === undefined || v === null || v === "") next.delete(k);
    else next.set(k, v);
  }
  return next;
}

/** Dashboard filters kept in the address bar, so a filtered view can be shared or reloaded. */
export function useUrlFilters<K extends string>(keys: readonly K[]): [Partial<Record<K, string>>, (patch: Partial<Record<K, string | undefined>>) => void] {
  const [sp, setSp] = useSearchParams();
  const key = keys.join(",");
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const values = useMemo(() => parseFilters(sp, keys), [sp, key]);
  const update = useCallback((patch: Partial<Record<K, string | undefined>>) => {
    setSp((cur) => serializeFilters(cur, patch as Record<string, string | undefined>), { replace: true });
  }, [setSp]);
  return [values, update];
}

/** The dashboard date range kept in the address bar (`range`, plus `start`/`end` when custom). */
export function useDateRange(fallback: RangeKind = "all") {
  const [f, set] = useUrlFilters(["range", "start", "end"] as const);
  const kind = (f.range as RangeKind) || fallback;
  const r = kind === "custom" ? { start: f.start ?? "", end: f.end ?? "" } : rangeFor(kind, new Date());
  return {
    kind, start: r.start || undefined, end: r.end || undefined,
    setKind: (k: RangeKind) => set({ range: k === fallback ? undefined : k, start: undefined, end: undefined }),
    setDates: (start: string, end: string) => set({ range: "custom", start, end }),
  };
}
