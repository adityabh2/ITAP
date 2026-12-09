/**
 * List state (search, filters, sort, page, page size) kept in the URL query string, so lists are shareable and
 * survive a refresh. See docs/PAGINATION_STANDARD.md.
 *
 *   const lp = useListParams();
 *   const [term, setTerm] = useSearchParam(lp);          // debounced ?q=
 *   useQuery({ queryKey: ["employees", lp.query], queryFn: () => get(`/employees${qs(lp.query)}`) });
 *   <DataPagination {...lp.pager(data?.total ?? 0)} />
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useDebouncedValue } from "@/hooks/useDebounce";
import { DEFAULT_PAGE_SIZE, PAGE_SIZES } from "@/components/ui/pagination";
import { PAST_END_EVENT } from "@/services/api-client";

export const LIST_PAGE_SIZE = DEFAULT_PAGE_SIZE;

export function useListParams(opts: { defaultPageSize?: number } = {}) {
  const [params, setParams] = useSearchParams();
  const get = useCallback((k: string, fallback = "") => params.get(k) ?? fallback, [params]);
  const page = Math.max(1, Math.floor(Number(params.get("page") ?? 1)) || 1);
  const rawSize = Number(params.get("page_size") ?? opts.defaultPageSize ?? DEFAULT_PAGE_SIZE);
  const pageSize = (PAGE_SIZES as readonly number[]).includes(rawSize) ? rawSize : (opts.defaultPageSize ?? DEFAULT_PAGE_SIZE);

  /** Update keys (empty string removes one). Any change other than the page itself returns to page 1. */
  const set = useCallback((patch: Record<string, string | number | null | undefined>) => {
    setParams((cur) => {
      const next = new URLSearchParams(cur);
      for (const [k, v] of Object.entries(patch)) {
        if (v === undefined || v === null || v === "") next.delete(k);
        else next.set(k, String(v));
      }
      if (!("page" in patch)) next.delete("page");
      if (next.get("page") === "1") next.delete("page");
      return next;
    }, { replace: true });
  }, [setParams]);

  /** Every URL parameter plus page/page_size, ready for `qs()` and as a query key. */
  const query = useMemo(() => {
    const o: Record<string, string | number> = {};
    params.forEach((v, k) => { if (v !== "") o[k] = v; });
    o.page = page;
    o.page_size = pageSize;
    return o;
  }, [params, page, pageSize]);

  // A page past the end (old link, rows deleted meanwhile) moves back to the last real page instead of showing an
  // empty "no results" state with no way back.
  useEffect(() => {
    const onPastEnd = (e: Event) => {
      const { page: p, last } = (e as CustomEvent<{ page: number; last: number }>).detail;
      if (p === page && last < page) set({ page: last > 1 ? last : "" });
    };
    window.addEventListener(PAST_END_EVENT, onPastEnd);
    return () => window.removeEventListener(PAST_END_EVENT, onPastEnd);
  }, [page, set]);

  /** Props for <DataPagination>. */
  const pager = useCallback((total: number) => ({
    page, pageSize, total,
    onPage: (p: number) => set({ page: p }),
    onPageSize: (n: number) => set({ page_size: n === DEFAULT_PAGE_SIZE ? "" : n }),
  }), [page, pageSize, set]);

  return { get, set, page, pageSize, params, query, pager };
}

/** A search box bound to the `q` query parameter, debounced before it reaches the URL (and the server). */
export function useSearchParam(lp: ReturnType<typeof useListParams>, key = "q") {
  const [term, setTerm] = useState(lp.get(key));
  const debounced = useDebouncedValue(term, 300);
  useEffect(() => {
    if (debounced.trim() !== lp.get(key)) lp.set({ [key]: debounced.trim() });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [debounced]);
  return [term, setTerm] as const;
}

/** Sort control value "<key>" or "-<key>". */
export function toggleSort(current: string, key: string, defaultDesc = false) {
  if (current === key) return `-${key}`;
  if (current === `-${key}`) return key;
  return defaultDesc ? `-${key}` : key;
}
