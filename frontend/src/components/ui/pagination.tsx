/**
 * The one pagination bar for every server-paginated list (docs/PAGINATION_STANDARD.md).
 * Shows "Showing 26–50 of 1,245 records", first/previous/next/last and a page-size selector.
 */
import { ChevronLeft, ChevronRight, ChevronsLeft, ChevronsRight } from "lucide-react";
import { Button } from "@/components/ui/button";

export const PAGE_SIZES = [25, 50, 100] as const;
export const DEFAULT_PAGE_SIZE = 25;

const fmt = new Intl.NumberFormat();

export function pageRange(page: number, pageSize: number, total: number) {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  const from = total === 0 ? 0 : (page - 1) * pageSize + 1; // > to when the page is past the end
  const to = Math.min(total, page * pageSize);
  return { pages, from, to };
}

export function DataPagination({ page, pageSize, total, onPage, onPageSize, noun = "records", className = "" }: {
  page: number; pageSize: number; total: number; onPage: (p: number) => void;
  /** Omit to hide the page-size selector. */
  onPageSize?: (n: number) => void; noun?: string; className?: string;
}) {
  const { pages, from, to } = pageRange(page, pageSize, total);
  const beyond = total > 0 && from > to;
  return (
    <nav aria-label="Pagination" className={`flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 px-4 py-2.5 text-xs text-slate-500 ${className}`}>
      <span aria-live="polite">
        {total === 0 ? `No ${noun}` : beyond ? `Page ${page} is past the end (${fmt.format(total)} ${noun})`
          : `Showing ${fmt.format(from)}–${fmt.format(to)} of ${fmt.format(total)} ${noun}`}
      </span>
      <div className="flex items-center gap-1">
        {onPageSize && (
          <label className="mr-2 flex items-center gap-1.5">
            <span>Rows</span>
            <select aria-label="Rows per page" value={pageSize} onChange={(e) => onPageSize(Number(e.target.value))}
              className="input h-control-sm w-auto px-1.5 py-0 text-xs">
              {PAGE_SIZES.map((n) => <option key={n} value={n}>{n}</option>)}
            </select>
          </label>
        )}
        <Button size="sm" variant="secondary" aria-label="First page" disabled={page <= 1} onClick={() => onPage(1)}><ChevronsLeft className="h-3.5 w-3.5" /></Button>
        <Button size="sm" variant="secondary" aria-label="Previous page" disabled={page <= 1} onClick={() => onPage(Math.min(page - 1, pages))}><ChevronLeft className="h-3.5 w-3.5" /></Button>
        <span className="px-2 tabular-nums">Page {fmt.format(page)} of {fmt.format(pages)}</span>
        <Button size="sm" variant="secondary" aria-label="Next page" disabled={page >= pages} onClick={() => onPage(page + 1)}><ChevronRight className="h-3.5 w-3.5" /></Button>
        <Button size="sm" variant="secondary" aria-label="Last page" disabled={page >= pages} onClick={() => onPage(pages)}><ChevronsRight className="h-3.5 w-3.5" /></Button>
      </div>
    </nav>
  );
}
