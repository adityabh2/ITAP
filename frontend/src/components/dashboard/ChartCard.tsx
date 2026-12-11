import type { ReactNode } from "react";
import { Download } from "lucide-react";
import { Button } from "@/components/ui/button";
import { SkeletonChart } from "@/components/ui/skeleton";
import { cn } from "@/utils";
import { downloadCsv } from "./csv";

/** A chart panel: title, optional subtitle and actions, CSV export of the data behind it, a skeleton while loading
 *  and a plain message when there is nothing to show. */
export function ChartCard({ title, subtitle, actions, csv, loading, empty, emptyText = "No data for these filters yet.",
  className, children, height = 260 }: {
  title: ReactNode; subtitle?: ReactNode; actions?: ReactNode; csv?: { rows: Record<string, unknown>[]; name: string; columns?: string[] };
  loading?: boolean; empty?: boolean; emptyText?: ReactNode; className?: string; children?: ReactNode; height?: number;
}) {
  return (
    <section className={cn("card chart-card flex min-w-0 flex-col", className)}>
      <header className="flex flex-wrap items-start justify-between gap-2 px-5 pb-1 pt-4">
        <div className="min-w-0">
          <h2 className="chart-title font-semibold text-slate-900">{title}</h2>
          {subtitle && <p className="mt-0.5 text-xs text-slate-500">{subtitle}</p>}
        </div>
        <div className="flex shrink-0 items-center gap-1.5">
          {actions}
          {csv && !loading && !empty && csv.rows.length > 0 && (
            <Button variant="ghost" size="sm" onClick={() => downloadCsv(csv.name, csv.rows, csv.columns)}
              aria-label={`Export ${typeof title === "string" ? title : "chart"} as CSV`}>
              <Download className="h-3.5 w-3.5" /> CSV
            </Button>
          )}
        </div>
      </header>
      <div className="min-w-0 flex-1 px-5 pb-4 pt-2">
        {loading ? <SkeletonChart height={height} /> : empty ? (
          <div className="grid place-items-center rounded-xl border border-dashed text-center text-sm text-slate-500"
            style={{ minHeight: Math.min(height, 180), borderColor: "var(--line)" }}><p className="px-4">{emptyText}</p></div>
        ) : children}
      </div>
    </section>
  );
}
