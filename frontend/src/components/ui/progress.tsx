import type { ReactNode } from "react";
import { cn } from "@/utils";

export function ProgressBar({ value, tone = "accent" }: { value: number; tone?: "accent" | "amber" | "red" }) {
  const c = {
    accent: "bg-accent-600",
    amber: "bg-amber-500",
    red: "bg-red-500",
  }[tone];
  return (
    <div className="h-2 w-full overflow-hidden rounded-full bg-slate-100" role="progressbar" aria-valuenow={value} aria-valuemin={0} aria-valuemax={100}>
      <div className={cn("h-full origin-left animate-grow-x rounded-full transition-[width] duration-base", c)} style={{ width: `${Math.min(100, Math.max(0, value))}%` }} />
    </div>
  );
}

/** 1–5 proficiency / rating pips. */
export function LevelPips({ value, max = 5, required }: { value?: number | null; max?: number; required?: number | null }) {
  return (
    <span className="inline-flex items-center gap-0.5" aria-label={`Level ${value ?? "unrated"} of ${max}`}>
      {Array.from({ length: max }, (_, i) => {
        const n = i + 1;
        const filled = value != null && n <= value;
        const isReq = required != null && n === required;
        return (
          <span key={n}
            className={cn("h-2 w-3.5 rounded-sm", filled ? "bg-accent-600" : "bg-slate-200", isReq && "ring-1 ring-amber-500 ring-offset-1")} />
        );
      })}
    </span>
  );
}

export function KeyValue({ items }: { items: [string, ReactNode][] }) {
  return (
    <dl className="grid grid-cols-1 gap-x-6 gap-y-3 sm:grid-cols-2">
      {items.map(([k, v]) => (
        <div key={k}>
          <dt className="text-xs font-medium text-slate-500">{k}</dt>
          <dd className="mt-0.5 text-sm text-slate-800">{v ?? "—"}</dd>
        </div>
      ))}
    </dl>
  );
}
