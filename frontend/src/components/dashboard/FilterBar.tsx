import type { ReactNode } from "react";
import { X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/utils";

export type FilterOption = { value: string; label: string };
export type FilterDef = { key: string; label: string; options: FilterOption[]; value?: string };

/** A row of select filters plus a Clear button. Each select lists only what the caller may see. */
export function FilterBar({ filters, onChange, onClear, leading, className }: {
  filters: FilterDef[]; onChange: (key: string, value: string | undefined) => void; onClear?: () => void;
  leading?: ReactNode; className?: string;
}) {
  const active = filters.some((f) => f.value);
  return (
    <div className={cn("card flex flex-wrap items-center gap-2 px-4 py-3", className)}>
      {leading}
      {filters.map((f) => (
        <label key={f.key} className="min-w-[140px] flex-1 sm:max-w-[210px]">
          <span className="sr-only">{f.label}</span>
          <select className="input h-8 py-0 text-[13px]" value={f.value ?? ""} onChange={(e) => onChange(f.key, e.target.value || undefined)}>
            <option value="">All {f.label.toLowerCase()}</option>
            {f.options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
          </select>
        </label>
      ))}
      {onClear && active && (
        <Button variant="ghost" size="sm" onClick={onClear}><X className="h-3.5 w-3.5" /> Clear</Button>
      )}
    </div>
  );
}
