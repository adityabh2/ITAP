/** The employee's own examinations by state and week-by-week / month-by-month averages. GET /dashboard/me/progress. */
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { TrendArea } from "@/components/charts";
import { ChartCard } from "@/components/dashboard";
import { Badge } from "@/components/ui";
import { get } from "@/services/api-client";
import { pct, trendOf, type Trend } from "@/features/performance-centre/centre";

type Point = { start: string; label: string; average: number | null; count: number };
type Progress = {
  counts: Record<"upcoming" | "available" | "in_progress" | "completed" | "missed", number>;
  summary: { average: number | null; evaluated: number; this_week: number | null; last_week: number | null; month: number | null; trend: Trend };
  weekly: Point[]; monthly: Point[];
};
const STATES: [keyof Progress["counts"], string, "blue" | "green" | "amber" | "red" | "slate"][] = [
  ["upcoming", "Upcoming", "slate"], ["available", "Available", "blue"], ["in_progress", "In progress", "amber"], ["completed", "Submitted", "green"], ["missed", "Missed", "red"],
];

export function MyProgress() {
  const q = useQuery({ queryKey: ["my-progress"], queryFn: () => get<Progress>("/dashboard/me/progress") });
  const d = q.data;
  const weekly = (d?.weekly ?? []).filter((w) => w.average != null);
  const monthly = (d?.monthly ?? []).filter((m) => m.average != null);
  const t = trendOf(d?.summary.trend ?? null);
  const note = "Only results released to you are included. Examinations you have not taken are not counted as zero.";
  return (
    <div className="space-y-5">
      <div className="card flex flex-wrap items-center gap-x-6 gap-y-3 px-5 py-4" aria-busy={q.isLoading}>
        <h2 className="text-sm font-semibold text-slate-900">My examinations</h2>
        <ul className="flex flex-wrap gap-2">
          {STATES.map(([key, label, tone]) => (
            <li key={key}><Link to={key === "completed" ? "/my/progress/results" : "/my/exams"} className="rounded-full focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-500">
              <Badge tone={tone} className="px-2.5 py-1 text-xs transition-transform duration-150 hover:scale-105">{label} <span className="ml-1.5 tabular-nums">{d ? d.counts[key] : "–"}</span></Badge>
            </Link></li>
          ))}
        </ul>
        {d && (
          <dl className="ml-auto flex gap-6 text-right">
            {([["This week", d.summary.this_week], ["Last week", d.summary.last_week], ["This month", d.summary.month]] as const).map(([k, v]) => (
              <div key={k}><dt className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">{k}</dt><dd className="text-base font-semibold tabular-nums text-slate-900">{pct(v)}</dd></div>
            ))}
          </dl>
        )}
      </div>
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
        <ChartCard title="Weekly performance" subtitle={d?.summary.trend ? `Last 12 weeks · ${t.label}` : "Last 12 weeks"} loading={q.isLoading} empty={!weekly.length} emptyText={`No released results in the last 12 weeks. ${note}`}
          csv={{ name: "my-weekly-performance", rows: (d?.weekly ?? []).map((w) => ({ week_start: w.start, average: w.average, examinations: w.count })) }}>
          <TrendArea data={weekly} x="label" y="average" label="My weekly average score" unit="%" domain={[0, 100]} format={(v) => pct(v)} height={220} />
        </ChartCard>
        <ChartCard title="Monthly performance" subtitle="Last 12 months" loading={q.isLoading} empty={!monthly.length} emptyText={`No released results in the last 12 months. ${note}`}
          csv={{ name: "my-monthly-performance", rows: (d?.monthly ?? []).map((m) => ({ month: m.label, average: m.average, examinations: m.count })) }}>
          <TrendArea data={monthly} x="label" y="average" label="My monthly average score" unit="%" domain={[0, 100]} format={(v) => pct(v)} height={220} />
        </ChartCard>
      </div>
    </div>
  );
}
