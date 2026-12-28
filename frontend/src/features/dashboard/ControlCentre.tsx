/**
 * The Examination Control Centre: the first screen of whoever runs examinations. In order: eight figures, what runs now beside what waits
 * for a decision, what comes next, then trends. It comes from one request (GET /dashboard/home, sections control, summary and overview) and
 * is refreshed every 20 seconds. Employees' examinations only. Figures a person may not see are left out, never shown as zero.
 */
import { useQuery } from "@tanstack/react-query";
import { Activity, CalendarClock, CalendarDays, CheckCircle2, ClipboardCheck, Hourglass, Percent, Radio, Repeat, ShieldAlert, Target, FileSearch, TrendingUp } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { ChartCard, FilterBar, Hero3D, KpiTile, RangeChips, SkillBars, useDateRange, useUrlFilters } from "@/components/dashboard";
import { Donut, TrendArea } from "@/components/charts";
import { Badge, Button, Card, CardHeader, EmptyState, ErrorBox, SkeletonCard, TBody, THead, Table, Td, Th } from "@/components/ui";
import { useAuth } from "@/contexts/AuthContext";
import { pct } from "@/features/performance-centre/centre";
import { get, qs } from "@/services/api-client";
import { fmtDateTime } from "@/utils";
import { PeriodBars, SkillBands } from "./charts";
import type { Overview } from "./parts";
import { change, completionOf, homeQuery, openOf, timeLeft, type Control, type ControlRow, type Summary } from "./summary";
import { FLAGS, OUTCOME, ToDo } from "./shared";

type Data = { control: Control | null; summary: Summary | null; overview: Overview | null };
const people = (n: number) => `${n} ${n === 1 ? "person" : "people"}`;
const where = (r: ControlRow) => (r.departments.length > 2 ? `${r.departments.slice(0, 2).join(", ")} and ${r.departments.length - 2} more` : r.departments.join(", ") || "No department");

export function ControlCentre({ switcher, notices }: { switcher?: ReactNode; notices?: ReactNode }) {
  const { can } = useAuth();
  const range = useDateRange("quarter");
  const [f, setF] = useUrlFilters(["department_id"] as const);
  const url = `/dashboard/home${homeQuery({ department_id: f.department_id, start: range.start, end: range.end }, ["control", "summary", "overview"])}`;
  const q = useQuery({ queryKey: ["dashboard-home", url], queryFn: () => get<Data>(url), placeholderData: (p) => p, refetchInterval: 20_000 });
  const depts = useQuery({ queryKey: ["opt-departments"], queryFn: () => get<any>("/departments"), staleTime: 5 * 60_000, retry: false }).data;
  const options = (Array.isArray(depts) ? depts : depts?.items ?? []).map((d: any) => ({ value: String(d.id), label: d.name }));
  const c = q.data?.control ?? undefined, s = q.data?.summary ?? undefined, o = q.data?.overview ?? undefined;
  const k = c?.kpis, watches = can("integrity.view"), loading = q.isLoading;

  return (
    <div className="space-y-5">
      <Hero3D title="Examination Control Centre"
        text={!c ? "Examinations running now, coming next, and what needs you." : c.kpis.active ? `${c.kpis.active} ${c.kpis.active === 1 ? "examination is" : "examinations are"} open and ${people(c.kpis.writing_now)} ${c.kpis.writing_now === 1 ? "is" : "are"} writing now.`
          : c.upcoming[0] ? `Nothing is running. The next one opens ${fmtDateTime(c.upcoming[0].opens_at)}.` : "Nothing is running or scheduled."}
        actions={<>
          <Button asChild><Link to="/admin/exams/create"><ClipboardCheck aria-hidden className="h-4 w-4" /> Create Examination</Link></Button>
          <Button variant="secondary" asChild><Link to="/admin/assess/quick?often=weekly"><Repeat aria-hidden className="h-4 w-4" /> Create Recurring Test</Link></Button>
        </>}
        ring={{ value: s?.kpis.completion_rate, label: "examinations completed" }}
        facts={k ? [{ label: "writing now", value: k.writing_now, to: watches ? "/admin/security/live" : undefined }, { label: "still to come", value: k.upcoming, to: "/admin/exams/calendar" }] : []} />
      <nav aria-label="Examination shortcuts" className="flex flex-wrap gap-2">
        <Button variant="secondary" size="sm" asChild><Link to="/admin/exams/calendar"><CalendarDays aria-hidden className="h-4 w-4" /> View Calendar</Link></Button>
        {watches && <Button variant="secondary" size="sm" asChild><Link to="/admin/security/live"><Radio aria-hidden className="h-4 w-4" /> Monitor Live Examinations</Link></Button>}
        {can("assessments.results") && <Button variant="secondary" size="sm" asChild><Link to="/admin/results/employees"><TrendingUp aria-hidden className="h-4 w-4" /> Review Results</Link></Button>}
        <span className="ml-auto">{switcher}</span>
      </nav>
      {notices}
      <FilterBar filters={options.length ? [{ key: "department_id", label: "Departments", options, value: f.department_id }] : []} onChange={(key, v) => setF({ [key]: v })} onClear={() => setF({ department_id: undefined })}
        leading={<RangeChips value={range.kind} onChange={range.setKind} start={range.start} end={range.end} onDates={range.setDates} kinds={["month", "quarter", "custom"]} />} />
      {q.error && !q.data ? <ErrorBox error={q.error} onRetry={() => q.refetch()} /> : <>
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <KpiTile loading={loading} tone="teal" icon={<Activity />} label="Active examinations" value={k?.active ?? 0} href="/admin/exams/assessments" hint="open now" />
          <KpiTile loading={loading} tone="indigo" icon={<CalendarClock />} label="Upcoming examinations" value={k?.upcoming ?? 0} href="/admin/exams/calendar" />
          <KpiTile loading={loading} tone="teal" icon={<CheckCircle2 />} label="Completed examinations" value={k?.completed ?? 0} href="/admin/exams/assessments" hint="closed in this period" />
          <KpiTile loading={loading} tone="amber" icon={<Hourglass />} label="Pending attempts" value={k?.pending_attempts ?? 0} href="/admin/exams/assessments" hint="open and not handed in" />
          {s && <KpiTile loading={loading} tone="violet" icon={<Target />} label="Average score" value={pct(s.kpis.average)} delta={change(s.kpis.average, s.previous.average)} deltaLabel={` compared with the ${s.period.days} days before`}
            hint={`${s.kpis.evaluated} results`} href="/admin/results/employees" />}
          {s && <KpiTile loading={loading} tone="indigo" icon={<Percent />} label="Completion rate" value={pct(s.kpis.completion_rate)} hint="of those whose time is over" href="/admin/results/reports" />}
          {k?.flagged_sessions != null && <KpiTile loading={loading} tone={k.flagged_sessions ? "amber" : "teal"} icon={<ShieldAlert />} label="Flagged sessions" value={k.flagged_sessions} href="/admin/security/incidents" hint="in this period" />}
          {k?.pending_reviews != null && <KpiTile loading={loading} tone={k.pending_reviews ? "red" : "teal"} icon={<FileSearch />} label="Incident reviews" value={k.pending_reviews} href="/admin/security/incidents?status=pending" hint="waiting for a decision" />}
        </div>
        <div className="grid grid-cols-1 gap-5 xl:grid-cols-3">
          <div className="min-w-0 xl:col-span-2">{loading ? <SkeletonCard lines={5} /> : <LiveNow rows={c?.live ?? []} watches={watches} />}</div>
          <ToDo o={o} loading={loading} incidents={k?.pending_reviews ?? 0} />
        </div>
        {loading ? <SkeletonCard lines={5} /> : <Upcoming rows={c?.upcoming ?? []} total={k?.upcoming ?? 0} />}
        {s !== undefined || loading ? <Trends s={s} loading={loading} /> : null}
      </>}
    </div>
  );
}

/** Open examinations with how far their people are. */
function LiveNow({ rows, watches }: { rows: ControlRow[]; watches: boolean }) {
  return (
    <Card>
      <CardHeader title={<span className="inline-flex items-center gap-2">{rows.length > 0 && <i aria-hidden className="live-dot" />}Live examinations</span>} description="Refreshes by itself every 20 seconds."
        actions={watches && rows.length > 0 ? <Link to="/admin/security/live" className="text-xs font-semibold text-accent-700 hover:underline">Who is writing</Link> : undefined} />
      {!rows.length ? <EmptyState icon={<Radio />} title="No examination is open" description="Progress, device interruptions and alerts appear here while people write." /> : (
        <ul className="divide-y divide-slate-100">{rows.map((r) => {
          const done = r.participants ? Math.round((r.completed / r.participants) * 100) : 0;
          return (
            <li key={r.instance_id} className="px-5 py-4">
              <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
                <Link to={`/admin/instances/${r.instance_id}`} className="min-w-0 truncate font-semibold text-slate-900 hover:underline">{r.name}</Link>
                <span className="text-xs text-slate-500">{timeLeft(r.closes_at)}</span>
              </div>
              <div className="live-bar mt-2.5" role="img" aria-label={`${r.completed} of ${r.participants} finished, ${r.in_progress} writing`}>
                <span data-part="done" style={{ width: `${done}%` }} /><span data-part="now" style={{ width: `${r.participants ? (r.in_progress / r.participants) * 100 : 0}%` }} />
              </div>
              <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-slate-600">
                <span><b className="tabular-nums text-slate-900">{r.in_progress}</b> writing</span><span><b className="tabular-nums text-slate-900">{r.completed}</b> of {r.participants} finished</span>
                {!!r.interruptions && <span className="text-amber-800">{r.interruptions} device or connection {r.interruptions === 1 ? "interruption" : "interruptions"}</span>}
                {!!r.alerts && <Link className="font-semibold text-red-700 hover:underline" to={`/admin/security/live${qs({ instance_id: r.instance_id })}`}>{r.alerts} open {r.alerts === 1 ? "alert" : "alerts"}</Link>}
              </div>
            </li>);
        })}</ul>)}
    </Card>
  );
}

function Upcoming({ rows, total }: { rows: ControlRow[]; total: number }) {
  return (
    <Card>
      <CardHeader title="Upcoming examinations" description={total > rows.length ? `The next ${rows.length} of ${total}.` : undefined} actions={<Link to="/admin/exams/calendar" className="text-xs font-semibold text-accent-700 hover:underline">Examination Calendar</Link>} />
      {!rows.length ? <EmptyState icon={<CalendarClock />} title="Nothing is scheduled" action={<Button size="sm" asChild><Link to="/admin/exams/create">Create Examination</Link></Button>} /> : (
        <Table sticky className="max-h-[440px]">
          <THead><Th>Examination</Th><Th>Department</Th><Th>Participants</Th><Th>Opens</Th><Th>Duration</Th><Th>Status</Th><Th><span className="sr-only">Action</span></Th></THead>
          <TBody>{rows.map((r) => (
            <tr key={r.instance_id}>
              <Td className="font-medium text-slate-900">{r.name}</Td><Td>{where(r)}</Td><Td className="tabular-nums">{r.participants}</Td><Td className="whitespace-nowrap">{fmtDateTime(r.opens_at)}</Td>
              <Td className="whitespace-nowrap">{r.duration_minutes ? `${r.duration_minutes} min` : "—"}</Td><Td><Badge tone={r.published ? "green" : "slate"}>{r.published ? "Announced" : "Scheduled"}</Badge></Td>
              <Td className="text-right"><Button variant="ghost" size="sm" asChild><Link to={`/admin/instances/${r.instance_id}`} aria-label={`Open ${r.name}`}>Open</Link></Button></Td>
            </tr>))}</TBody>
        </Table>)}
    </Card>
  );
}

function Trends({ s, loading }: { s?: Summary; loading: boolean }) {
  const weekly = (s?.weekly ?? []).map((w) => ({ ...w, open: openOf(w) }));
  const months = (s?.monthly ?? []).map((m) => ({ ...m, rate: completionOf(m) }));
  const scored = months.filter((m) => m.average != null), from = months.findIndex((m) => m.rate != null);
  const flags = (s?.flag_weeks ?? []).map((w) => ({ ...w, waiting: w.raised - w.reviewed }));
  const depts = (s?.departments ?? []).filter((d) => d.average != null).sort((a, b) => b.average! - a.average!);
  return <>
    <div className="grid grid-cols-1 gap-5 xl:grid-cols-3">
      <ChartCard className="xl:col-span-2" title="Weekly examination activity" subtitle="Who was assigned, and what came of it. Last 12 weeks" loading={loading} empty={!weekly.some((w) => w.assigned)}
        csv={{ name: "weekly-activity", rows: weekly.map((w) => ({ week_start: w.start, assigned: w.assigned, completed: w.completed, not_finished: w.open, missed: w.missed })) }}>
        <PeriodBars data={weekly} series={OUTCOME} label="Weekly examination activity" />
      </ChartCard>
      <ChartCard title="Passed and failed" subtitle="Results in this period" loading={loading} empty={!s || !(s.pass_fail.passed + s.pass_fail.failed)} csv={{ name: "passed-failed", rows: s ? [s.pass_fail] : [] }}>
        {s && <Donut data={[{ label: "Passed", value: s.pass_fail.passed }, { label: "Failed", value: s.pass_fail.failed }]} centerLabel="results" size={184} />}
      </ChartCard>
      <ChartCard className="xl:col-span-2" title="Average score by month" subtitle="Evaluated examinations, last 12 months" loading={loading} empty={!scored.length} csv={{ name: "monthly-average", rows: scored.map((m) => ({ month: m.label, average: m.average, results: m.count })) }}>
        <TrendArea data={scored} x="label" y="average" label="Average score" unit="%" domain={[0, 100]} format={(v) => pct(v)} height={230} />
      </ChartCard>
      <ChartCard title="Completion by month" subtitle="Share handed in once the time was over" loading={loading} empty={from < 0} csv={{ name: "monthly-completion", rows: months.map((m) => ({ month: m.label, completed: m.completed, missed: m.missed, completion_percent: m.rate })) }}>
        <PeriodBars data={from < 0 ? [] : months.slice(from)} series={[{ key: "rate", label: "Completed", tone: "good" }]} label="Completion by month" unit="%" max={100} height={230} />
      </ChartCard>
    </div>
    <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
      <ChartCard title="Department averages" subtitle="Score and participation in this period" loading={loading} empty={!depts.length} csv={{ name: "department-performance", rows: s?.departments ?? [] }}>
        <SkillBars items={depts.slice(0, 8).map((d) => ({ id: d.department, name: d.department, percent: d.average, hint: `${d.completed} of ${d.assigned} took part` }))} />
      </ChartCard>
      <ChartCard title="Skill performance" subtitle="People by their average score on each skill" loading={loading} empty={!s?.skills.length} csv={{ name: "skill-levels", rows: s?.skills ?? [] }}>
        <SkillBands skills={s?.skills ?? []} />
      </ChartCard>
    </div>
    {s?.flag_weeks != null && <ChartCard title="Proctoring incidents" subtitle="Signals for a person to look at, not proof of misconduct" loading={loading} empty={!flags.some((w) => w.raised)} emptyText="No incidents in the last 12 weeks."
      actions={<Link to="/admin/security/incidents" className="text-xs font-semibold text-accent-700 hover:underline">Open incidents</Link>} csv={{ name: "integrity-flags", rows: flags.map((w) => ({ week_start: w.start, raised: w.raised, reviewed: w.reviewed, waiting: w.waiting })) }}>
      <PeriodBars data={flags} series={FLAGS} label="Proctoring incidents by week" height={200} />
    </ChartCard>}
  </>;
}
