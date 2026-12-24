/** Question Bank selection (design 2026-12-08): hand-picked ids that survive paging, or "all matching" the current
 *  filters except the rows unticked since. Changing a filter clears it, so nothing outside the filters can stay selected. Pure functions; the page
 *  keeps the state in React. */
/** `ids`: the picked rows, or while `all` is on, the rows left out. */
export type Selection = { ids: Set<number>; all: boolean; filterKey: string };

/** Filter keys the server accepts for a selection (sort and paging never change what is selected). */
export const SELECTION_FILTER_KEYS = ["q", "qtype", "category_id", "skill_id", "difficulty", "status", "tag", "module_id", "source"] as const;

export const emptySelection = (filterKey: string): Selection => ({ ids: new Set(), all: false, filterKey });

export function syncFilter(s: Selection, filterKey: string): Selection {
  return s.filterKey === filterKey ? s : emptySelection(filterKey);
}

export function togglePage(s: Selection, pageIds: number[], on: boolean): Selection {
  const ids = new Set(s.ids);
  for (const id of pageIds) (on !== s.all ? ids.add(id) : ids.delete(id));
  return { ...s, ids };
}

/** Tick or untick one row. While "all matching" is on, unticking leaves only that row out. */
export function toggleOne(s: Selection, id: number): Selection {
  const ids = new Set(s.ids);
  ids.has(id) ? ids.delete(id) : ids.add(id);
  return { ...s, ids };
}

export const selectAllMatching = (s: Selection): Selection => ({ ...s, all: true, ids: new Set() });

export const isSelected = (s: Selection, id: number) => s.all !== s.ids.has(id);

export function headerState(s: Selection, pageIds: number[]): "all" | "some" | "none" {
  const n = pageIds.filter((id) => isSelected(s, id)).length;
  if (n && n === pageIds.length) return "all";
  return n || s.all || s.ids.size ? "some" : "none";
}

export const selectedCount = (s: Selection, total: number) => (s.all ? Math.max(0, total - s.ids.size) : s.ids.size);

/** Request body for /questions/bulk-action and /questions/export. */
export function bulkBody(s: Selection, filters: Record<string, string | undefined>, total: number) {
  const filter: Record<string, string> = {};
  for (const k of SELECTION_FILTER_KEYS) if (filters[k]) filter[k] = filters[k]!;
  // Picked ids carry their filter too: the server skips any that have since left the list.
  if (!s.all) return { ids: [...s.ids].sort((a, b) => a - b), filter };
  return { filter, expected_total: total, ...(s.ids.size ? { exclude_ids: [...s.ids].sort((a, b) => a - b) } : {}) };
}
