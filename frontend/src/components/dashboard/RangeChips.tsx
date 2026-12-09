import { cn } from "@/utils";
import type { RangeKind } from "./useUrlFilters";

const LABELS: Record<RangeKind, string> = { all: "All time", week: "This week", month: "This month", quarter: "This quarter", custom: "Custom" };

/** Quick date ranges; "Custom" reveals the two date inputs. */
export function RangeChips({ value, onChange, start, end, onDates, kinds = ["week", "month", "quarter", "custom"] }: {
  value: RangeKind | undefined; onChange: (k: RangeKind) => void; start?: string; end?: string;
  onDates?: (start: string, end: string) => void; kinds?: RangeKind[];
}) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      <div role="radiogroup" aria-label="Date range" className="inline-flex rounded-control border bg-white p-0.5" style={{ borderColor: "var(--control-line)" }}>
        {kinds.map((k) => (
          <button key={k} type="button" role="radio" aria-checked={value === k} onClick={() => onChange(k)}
            className={cn("rounded-md px-2.5 py-1 text-xs font-medium transition-colors",
              value === k ? "bg-accent-600 text-white" : "text-slate-600 hover:bg-slate-100")}>{LABELS[k]}</button>
        ))}
      </div>
      {value === "custom" && onDates && (
        <div className="flex items-center gap-1.5 text-xs text-slate-500">
          <input type="date" aria-label="From" className="input h-8 w-auto" value={start ?? ""} max={end || undefined}
            onChange={(e) => onDates(e.target.value, end ?? "")} />
          <span>to</span>
          <input type="date" aria-label="To" className="input h-8 w-auto" value={end ?? ""} min={start || undefined}
            onChange={(e) => onDates(start ?? "", e.target.value)} />
        </div>
      )}
    </div>
  );
}
