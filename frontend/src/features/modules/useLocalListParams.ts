/**
 * The same shape as `useListParams`, but kept in component state instead of the URL. Used for lists that live
 * inside a dialog on top of another URL-driven list (the module manager over the modules page), so their search,
 * filters, sort and page never collide with the page's own `?q=&status=&page=` keys. Works with `SortTh`,
 * `useSearchParam`, `hasFilters`, `clearFilters` and `<DataPagination {...lp.pager(total)} />`.
 */
import { useCallback, useMemo, useState } from "react";
import { DEFAULT_PAGE_SIZE, PAGE_SIZES } from "@/components/ui/pagination";

type Patch = Record<string, string | number | null | undefined>;

export function useLocalListParams(initial: Record<string, string> = {}) {
  const [state, setState] = useState<Record<string, string>>(initial);
  const get = useCallback((k: string, fallback = "") => state[k] || fallback, [state]);
  const page = Math.max(1, Math.floor(Number(state.page ?? 1)) || 1);
  const rawSize = Number(state.page_size ?? DEFAULT_PAGE_SIZE);
  const pageSize = (PAGE_SIZES as readonly number[]).includes(rawSize) ? rawSize : DEFAULT_PAGE_SIZE;

  /** Update keys (empty string removes one). Any change other than the page itself returns to page 1. */
  const set = useCallback((patch: Patch) => {
    setState((cur) => {
      const next = { ...cur };
      for (const [k, v] of Object.entries(patch)) {
        if (v === undefined || v === null || v === "") delete next[k];
        else next[k] = String(v);
      }
      if (!("page" in patch) || next.page === "1") delete next.page;
      return next;
    });
  }, []);

  const params = useMemo(() => new URLSearchParams(state), [state]);
  const query = useMemo(() => {
    const o: Record<string, string | number> = {};
    for (const [k, v] of Object.entries(state)) if (v !== "") o[k] = v;
    o.page = page;
    o.page_size = pageSize;
    return o;
  }, [state, page, pageSize]);

  const pager = useCallback((total: number) => ({
    page, pageSize, total,
    onPage: (p: number) => set({ page: p }),
    onPageSize: (n: number) => set({ page_size: n === DEFAULT_PAGE_SIZE ? "" : n }),
  }), [page, pageSize, set]);

  return { get, set, page, pageSize, params, query, pager };
}

export type LocalListParams = ReturnType<typeof useLocalListParams>;
