/**
 * Small list helpers shared by the people / organisation / skills / learning / operations lists.
 * Paging, search, filters and sort live in the URL via `useListParams` (docs/PAGINATION_STANDARD.md); these only
 * add a sortable column header and a typed page envelope.
 */
import type { ReactNode } from "react";
import { ArrowDown, ArrowUp, ArrowUpDown } from "lucide-react";
import { toggleSort, type useListParams } from "@/hooks/useListParams";
import { cn } from "@/utils";

export type Page<T> = { items: T[]; total: number; page: number; page_size: number; total_pages: number };

type LP = ReturnType<typeof useListParams>;

/**
 * Column header that sorts the list server-side. `defaultSort` is the list's default (it is kept out of the URL).
 * Exposes `aria-sort` so screen readers announce the current order.
 */
export function SortTh({ lp, k, children, defaultSort, defaultDesc = false, className }: {
  lp: LP; k: string; children: ReactNode; defaultSort: string; defaultDesc?: boolean; className?: string;
}) {
  const current = lp.get("sort", defaultSort);
  const active = current === k || current === `-${k}`;
  const desc = current.startsWith("-");
  const Icon = !active ? ArrowUpDown : desc ? ArrowDown : ArrowUp;
  const onClick = () => {
    const next = toggleSort(current, k, defaultDesc);
    lp.set({ sort: next === defaultSort ? "" : next });
  };
  return (
    <th className={cn("th", className)} aria-sort={active ? (desc ? "descending" : "ascending") : "none"}>
      <button type="button" onClick={onClick}
        className="inline-flex items-center gap-1 font-[inherit] tracking-[inherit] hover:text-slate-900 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent-500 rounded">
        {children}
        <Icon className={cn("h-3 w-3", active ? "text-accent-600" : "text-slate-300")} aria-hidden />
      </button>
    </th>
  );
}

/** "Clear filters" is offered only when one of `keys` is set in the URL. */
export function hasFilters(lp: LP, keys: string[]) {
  return keys.some((k) => !!lp.get(k));
}

export function clearFilters(lp: LP, keys: string[]) {
  lp.set(Object.fromEntries(keys.map((k) => [k, ""])));
}
