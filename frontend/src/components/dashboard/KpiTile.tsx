import type { CSSProperties, ReactNode } from "react";
import { Link } from "react-router-dom";
import { ArrowDownRight, ArrowUpRight } from "lucide-react";
import { Skeleton } from "@/components/ui/skeleton";
import { CountUp } from "@/components/ui/surface";
import { Sparkline } from "@/components/charts";
import { useTilt } from "@/hooks/useTilt";

export type KpiTone = "indigo" | "violet" | "teal" | "amber" | "red";

/** A plain number or "84.5%" can count up; anything else (a dash, text) is shown as given. */
export function countable(value: ReactNode): { value: number; decimals: number; suffix: string } | null {
  if (typeof value === "number" && Number.isFinite(value)) return { value, decimals: Number.isInteger(value) ? 0 : 1, suffix: "" };
  if (typeof value === "string" && /^-?\d+(\.\d+)?%$/.test(value)) {
    const v = parseFloat(value);
    return { value: v, decimals: Number.isInteger(v) ? 0 : 1, suffix: "%" };
  }
  return null;
}

/**
 * Compact KPI tile: label and icon on one line, the figure, then a small pill (change or hint) and an optional
 * sparkline of real values. The whole tile links when `href` is set.
 */
export function KpiTile({ icon, label, value, hint, delta, deltaLabel, tone = "indigo", href, loading, spark }: {
  icon: ReactNode; label: string; value: ReactNode; hint?: ReactNode; delta?: number | null; deltaLabel?: string;
  tone?: KpiTone; href?: string; loading?: boolean; spark?: (number | null | undefined)[];
}) {
  const link = useTilt<HTMLAnchorElement>(6);
  const up = (delta ?? 0) >= 0;
  const n = countable(value);
  const color = `var(--accent-${tone})`;
  const series = (spark ?? []).filter((v): v is number => typeof v === "number");
  const body = (
    <>
      <div className="flex items-start justify-between gap-2">
        <span className="flex min-h-[32px] items-center text-[12px] font-medium leading-4 text-slate-500">{label}</span>
        <span aria-hidden className="kpi-icon" style={{ background: `var(--tint-${tone})`, color }}>{icon}</span>
      </div>
      {loading && <Skeleton className="mt-1.5 h-7 w-14" />}
      {/* Mounted while loading too (hidden), so a number counts up from zero when the data arrives. */}
      <div hidden={loading} className="figure mt-0.5 text-[28px] leading-tight text-slate-900">
        {n ? <CountUp value={loading ? 0 : n.value} decimals={n.decimals} suffix={n.suffix} /> : (value ?? "—")}
      </div>
      <div className="mt-1.5 flex min-h-[20px] items-end justify-between gap-2">
        <span className="flex min-w-0 flex-wrap items-center gap-1">
          {!loading && delta != null && (
            <span className="kpi-pill" data-dir={up ? "up" : "down"} title={`${up ? "+" : ""}${delta}${deltaLabel ?? ""}`}>
              {up ? <ArrowUpRight className="h-3 w-3" /> : <ArrowDownRight className="h-3 w-3" />}{up ? "+" : ""}{delta}{deltaLabel?.trim().startsWith("%") ? "%" : ""}
            </span>
          )}
          {!loading && hint && <span className="kpi-pill" title={typeof hint === "string" ? hint : undefined}>{hint}</span>}
        </span>
        {series.length > 1 && <span className="w-14 shrink-0"><Sparkline data={series} color={color} height={20} area={false} strokeWidth={1.75} /></span>}
      </div>
    </>
  );
  const style = { "--kpi-c": color } as CSSProperties;
  return href ? <Link ref={link} to={href} className="kpi" style={style} aria-label={`${label}${loading || !["string", "number"].includes(typeof value) ? "" : `, ${value}`}: open details`}>{body}</Link> : <div className="kpi" style={style}>{body}</div>;
}
