/**
 * Examination figures for the admin dashboard: four key figures, the score trend beside what needs attention,
 * examination activity and what is coming up, then score distribution, monthly trend, departments, best scores and
 * flagged activity. Data: the summary section of GET /dashboard/home (the same as /performance-centre/summary), with
 * the dashboard's own filters. Nothing is invented: a figure with no evaluated examinations behind it shows a dash.
 */
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { CheckCircle2, ClipboardList, Target, Users } from "lucide-react";
import { DistributionBars, HorizontalBars, SegmentStrip, TrendArea } from "@/components/charts";
import { ChartCard, KpiTile } from "@/components/dashboard";
import { ErrorBox } from "@/components/ui";
import { qs } from "@/services/api-client";
import { PersonAvatar } from "@/features/employees/PersonAvatar";
import { pct, type Person } from "@/features/performance-centre/centre";
import type { Filters } from "./orgAnalytics";

type Point = { start: string; label: string; average: number | null; count: number };
export type Summary = {
  period: { start: string; end: string; days: number };
  kpis: { employees: number; active_employees: number; examinations: number; completed: number; upcoming: number; average: number | null; evaluated: number; attention: number };
  previous: { start: string; end: string; completed: number; average: number | null; evaluated: number };
  activity: Record<"scheduled" | "available" | "in_progress" | "completed" | "missed", number>;
  distribution: { label: string; count: number }[];
  weekly: Point[]; monthly: Point[];
  departments: { department: string; average: number | null; evaluated: number; assigned: number; completed: number; completion: number | null }[];
  employees: (Person & { average: number; evaluated: number; marks: number; max_marks: number })[];
  flags: Record<"total" | "tab_switch" | "camera" | "microphone" | "other" | "pending_review", number> | null;
};

const ACTIVITY: [keyof Summary["activity"], string][] = [["scheduled", "Scheduled"], ["available", "Available"], ["in_progress", "In progress"], ["completed", "Completed"], ["missed", "Missed"]];
const FLAGS: [keyof NonNullable<Summary["flags"]>, string][] = [["tab_switch", "Tab switches"], ["camera", "Camera"], ["microphone", "Microphone"], ["other", "Other"]];

/** Change against the period before, or null when either side has nothing to compare. */
export function change(now: number | null | undefined, before: number | null | undefined, relative = false): number | null {
  if (now == null || before == null) return null;
  if (!relative) return Math.round((now - before) * 10) / 10;
  return before === 0 ? null : Math.round(((now - before) / before) * 1000) / 10;
}

/** Share of the examinations assigned in the period that were completed, or null when none were assigned. */
export function completionRate(activity: Summary["activity"] | undefined): number | null {
  if (!activity) return null;
  const total = Object.values(activity).reduce((a, b) => a + b, 0);
  return total ? Math.round((activity.completed / total) * 1000) / 10 : null;
}

/** Examinations people can sit right now: open and not started, plus those in progress. */
export const activeNow = (activity: Summary["activity"] | undefined) => (activity ? activity.available + activity.in_progress : 0);

export type SummaryState = { data?: Summary | null; isLoading: boolean; error?: unknown; refetch: () => void };

/**
 * The examination part of the dashboard, most important first: four figures, the score trend beside what needs
 * attention, then examination activity and what is coming up, then the detail charts. `q` is the summary section of
 * the combined dashboard request; `attention` and `upcoming` are drawn by the page from the overview section.
 */
export function ExamPulse({ filters, q, attention, upcoming }: { filters: Filters; q: SummaryState; attention?: ReactNode; upcoming?: ReactNode }) {
  const { designation_id: _d, ...f } = filters;
  const d = q.data ?? undefined;
  const loading = q.isLoading;
  if (q.error) return <ErrorBox error={q.error} onRetry={() => q.refetch()} />;
  const k = d?.kpis;
  const vs = d ? ` vs previous ${d.period.days} days` : undefined;
  const weekly = (d?.weekly ?? []).filter((w) => w.average != null);
  const monthly = (d?.monthly ?? []).filter((m) => m.average != null);
  const activityTotal = d ? Object.values(d.activity).reduce((a, b) => a + b, 0) : 0;
  const depts = (d?.departments ?? []).filter((x) => x.average != null);
  const centre = `/admin/results/employees${qs({ start: d?.period.start, end: d?.period.end, department_id: f.department_id, module_id: f.module_id, assessment_id: f.assessment_id })}`;

  const rate = completionRate(d?.activity);
  const examActivity = (
    <ChartCard title="Examination activity" subtitle={`${activityTotal} assigned in this period`} loading={loading} empty={!activityTotal} height={240}
          csv={{ name: "examination-activity", rows: ACTIVITY.map(([key, label]) => ({ status: label, count: d?.activity[key] ?? 0 })) }}>
      {d && (
        <div className="space-y-4">
          <SegmentStrip label="Examinations by status" segments={ACTIVITY.map(([key, label]) => ({ label, value: d.activity[key] }))} />
          <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
            {ACTIVITY.map(([key, label]) => (
              <div key={key} className="flex items-baseline justify-between border-b border-slate-100 pb-1.5">
                <dt className="text-slate-600">{label}</dt><dd className="font-semibold tabular-nums text-slate-900">{d.activity[key]}</dd>
              </div>
            ))}
          </dl>
        </div>
      )}
    </ChartCard>
  );

  return (
    <div className="space-y-4">
      <div className="pop-in grid grid-cols-2 gap-3 lg:grid-cols-4">
        <KpiTile loading={loading} tone="indigo" icon={<Users />} label="Total employees" value={k?.employees ?? 0} href="/admin/people/employees"
          hint={k ? (k.active_employees === k.employees ? "all active" : `${k.active_employees} active`) : undefined} />
        <KpiTile loading={loading} tone="violet" icon={<ClipboardList />} label="Active examinations" value={activeNow(d?.activity)} href="/admin/exams/assessments"
          hint={k ? `${k.upcoming} upcoming` : undefined} />
        <KpiTile loading={loading} tone="teal" icon={<CheckCircle2 />} label="Completion rate" value={pct(rate)}
          hint={d ? `${d.activity.completed} of ${activityTotal} assigned` : undefined} spark={(d?.weekly ?? []).map((w) => w.count)} />
        <KpiTile loading={loading} tone="amber" icon={<Target />} label="Average score" value={pct(k?.average)}
          delta={change(k?.average, d?.previous.average)} deltaLabel={vs} spark={weekly.map((w) => w.average)} />
      </div>

      <div className="pop-in grid grid-cols-1 gap-4 xl:grid-cols-3">
        <ChartCard className="xl:col-span-2" title="Performance overview" subtitle="Average score by week, last 12 weeks, evaluated examinations only" loading={loading} empty={!weekly.length}
          csv={{ name: "weekly-average", rows: (d?.weekly ?? []).map((w) => ({ week_start: w.start, average: w.average, examinations: w.count })) }}>
          <TrendArea data={weekly} x="label" y="average" label="Weekly average score" unit="%" domain={[0, 100]} format={(v) => pct(v)} height={240} />
        </ChartCard>
        {attention ?? examActivity}
      </div>

      <div className="pop-in grid grid-cols-1 gap-4 xl:grid-cols-3">
        {attention && examActivity}
        {upcoming}
        <ChartCard title="Score distribution" subtitle="Evaluated examinations by score band" loading={loading} empty={!d?.distribution.some((b) => b.count)}
          csv={{ name: "score-distribution", rows: d?.distribution ?? [] }}>
          <DistributionBars data={d?.distribution ?? []} x="label" y="count" label="Examinations" height={230} />
        </ChartCard>
      </div>

      <div className="pop-in grid grid-cols-1 gap-4 xl:grid-cols-2">
        <ChartCard title="Monthly average score" subtitle="Last 12 months" loading={loading} empty={!monthly.length}
          csv={{ name: "monthly-average", rows: (d?.monthly ?? []).map((m) => ({ month: m.label, average: m.average, examinations: m.count })) }}>
          <TrendArea data={monthly} x="label" y="average" label="Monthly average score" unit="%" domain={[0, 100]} format={(v) => pct(v)} height={230} />
        </ChartCard>
        <ChartCard title="Department performance" subtitle="Average score and completion in this period" loading={loading} empty={!depts.length}
          csv={{ name: "department-performance", rows: d?.departments ?? [] }}>
          <HorizontalBars items={depts.map((x) => ({ label: x.department, value: x.average!, hint: x.completion == null ? undefined : `${x.completion}% completed` }))}
            format={(v) => pct(v)} max={100} limit={8} />
        </ChartCard>
      </div>

      <div className="pop-in grid grid-cols-1 gap-4 xl:grid-cols-3">
        <ChartCard className="xl:col-span-2" title="Employee performance" subtitle="Highest average scores in this period" loading={loading} empty={!d?.employees.length} height={0}
          actions={<Link to={centre} className="text-xs font-semibold text-accent-700 hover:underline">All employees</Link>}
          csv={{ name: "employee-performance", rows: (d?.employees ?? []).map((e) => ({ employee: e.name, department: e.department, average: e.average, evaluated: e.evaluated, marks: e.marks, total_marks: e.max_marks })) }}>
          <ol className="divide-y divide-slate-100">
            {(d?.employees ?? []).map((e, i) => (
              <li key={e.id}>
                <Link to={`/admin/results/employees/${e.id}`} className="flex items-center gap-3 rounded-lg px-2 py-2 transition-colors hover:bg-slate-50">
                  <span className="w-5 text-right text-xs font-semibold tabular-nums text-slate-400">{i + 1}</span>
                  <PersonAvatar name={e.name} seed={e.id} size="sm" />
                  <span className="min-w-0 flex-1"><span className="block truncate text-sm font-medium text-slate-900">{e.name}</span>
                    <span className="block truncate text-xs text-slate-500">{e.department ?? "No department"} · {e.marks} / {e.max_marks} marks · {e.evaluated} exam{e.evaluated === 1 ? "" : "s"}</span></span>
                  <span className="text-sm font-semibold tabular-nums text-slate-900">{pct(e.average)}</span>
                </Link>
              </li>
            ))}
          </ol>
        </ChartCard>
        {d?.flags !== null && (
          <ChartCard title="Flagged activity" subtitle="Signals for a person to review, not proof of misconduct" loading={loading} empty={!d?.flags?.total} emptyText="No flagged activity in this period." height={0}
            actions={<Link to="/admin/security/incidents" className="text-xs font-semibold text-accent-700 hover:underline">Review</Link>}>
            {d?.flags && (
              <div>
                <p className="text-3xl font-semibold tabular-nums text-slate-900">{d.flags.total}<span className="ml-2 text-sm font-normal text-slate-500">flags · {d.flags.pending_review} waiting for review</span></p>
                <dl className="mt-3 grid grid-cols-2 gap-2">
                  {FLAGS.map(([key, label]) => (
                    <div key={key} className="rounded-control bg-slate-50 px-3 py-2"><dt className="text-xs text-slate-500">{label}</dt><dd className="text-lg font-semibold tabular-nums text-slate-900">{d.flags![key]}</dd></div>
                  ))}
                </dl>
              </div>
            )}
          </ChartCard>
        )}
      </div>
    </div>
  );
}
