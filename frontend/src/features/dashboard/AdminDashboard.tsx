/**
 * Dashboard for administrators, HR and team leads: employees only (candidates have their own Recruitment Dashboard),
 * within what the caller may see. In order: six figures, what happened this week beside what needs a person, scores
 * and completion, departments and skills, progress and integrity, then the employee table. Filters live in the
 * address bar and reach every figure except the to-do list, which always shows everything that is waiting. The page
 * comes from one request (GET /dashboard/home) plus the table. A series without data says so; nothing is estimated.
 */
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, CalendarClock, CheckCircle2, ClipboardCheck, ClipboardList, FileSearch, RefreshCw, Target, UserCheck, Users } from "lucide-react";
import { Link } from "react-router-dom";
import { ChartCard, FilterBar, Hero3D, KpiTile, RangeChips, SkillBars, useDateRange, useUrlFilters, type FilterDef } from "@/components/dashboard";
import { DistributionBars, Donut, TrendArea } from "@/components/charts";
import { Button, Card, CardHeader, EmptyState, ErrorBox, SkeletonCard } from "@/components/ui";
import { PendingRegistrationsCard } from "@/features/employees/PendingRegistrations";
import { pct } from "@/features/performance-centre/centre";
import { useSetupStatus } from "@/features/setup/api";
import { isEmptyOrganisation, needsSetup } from "@/features/setup/model";
import type { Overview as Automation } from "@/features/assessment-automation/model";
import { useAuth } from "@/contexts/AuthContext";
import { get, qs } from "@/services/api-client";
import { cn, fmtDateTime } from "@/utils";
import { PeriodBars, SkillBands, StatusSplit, type Series } from "./charts";
import { EmployeeTable } from "./EmployeeTable";
import { DepartmentGapsCard, PeopleAttentionCard, REVIEW_LABELS, SkillGapsCard, type Overview } from "./parts";
import { OnboardingPanel, useOnboarding } from "./OnboardingPanel";
import { SetupChecklist } from "./SetupChecklist";
import { change, completionOf, homeQuery, openOf, type BasicKpis, type Filters, type Summary } from "./summary";

/** GET /dashboard/home: a section the caller may not see, or did not ask for, is null. */
type Home = { overview: Overview | null; analytics: { kpis: BasicKpis } | null; summary: Summary | null };

const OUTCOME: Series[] = [{ key: "completed", label: "Completed", tone: "good" }, { key: "open", label: "Not finished yet", tone: "open" }, { key: "missed", label: "Missed", tone: "look" }];
const PROGRESS: Series[] = [{ key: "improved", label: "Improved", tone: "good" }, { key: "steady", label: "About the same", tone: "open" }, { key: "fell", label: "Fell", tone: "look" }];
const FLAGS: Series[] = [{ key: "reviewed", label: "Reviewed", tone: "good" }, { key: "waiting", label: "Waiting for review", tone: "look" }];

function greeting() {
  const h = new Date().getHours();
  return h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
}
const asList = (x: any): any[] => (Array.isArray(x) ? x : x?.items ?? []);

/** Picker options from the existing list endpoints; each is already limited to what the caller may see. */
function useFilterOptions(withSkills: boolean) {
  const opt = { staleTime: 5 * 60_000, retry: false } as const;
  const depts = useQuery({ queryKey: ["opt-departments"], queryFn: () => get<any>("/departments"), ...opt });
  const desigs = useQuery({ queryKey: ["opt-designations"], queryFn: () => get<any>("/designations"), ...opt });
  const people = useQuery({ queryKey: ["opt-employees"], queryFn: () => get<any[]>("/employees/options"), ...opt });
  const skills = useQuery({ queryKey: ["opt-skills"], queryFn: () => get<any>("/skills"), ...opt, enabled: withSkills });
  const o = (rows: any[], label: (r: any) => string) => rows.map((r) => ({ value: String(r.id), label: label(r) }))
    .sort((a, b) => a.label.localeCompare(b.label));
  return {
    department_id: o(asList(depts.data), (r) => r.name), designation_id: o(asList(desigs.data), (r) => r.name),
    user_id: o(asList(people.data), (r) => r.full_name), skill_id: o(asList(skills.data), (r) => r.name),
  };
}

export default function Dashboard() {
  const { me, can } = useAuth();
  const range = useDateRange("quarter");
  const [f, setF] = useUrlFilters(["department_id", "designation_id", "user_id", "skill_id"] as const);
  const results = can("reports.view") || can("assessments.results");
  const filters: Filters = { ...f, skill_id: results ? f.skill_id : undefined, start: range.start, end: range.end };
  const url = `/dashboard/home${homeQuery(filters, ["overview", results ? "summary" : "analytics"])}`;
  const home = useQuery({ queryKey: ["dashboard-home", url], queryFn: () => get<Home>(url), placeholderData: (p) => p, refetchInterval: 60_000 });
  const o = home.data?.overview ?? undefined;
  const s = home.data?.summary ?? undefined;
  const team = o?.scope === "team";
  const onboards = can("onboarding.manage") || can("onboarding.approve");
  const setup = useSetupStatus(!team);
  const empty = !team && isEmptyOrganisation(setup.data);

  const options = useFilterOptions(results);
  const defs: FilterDef[] = [
    { key: "department_id", label: "Departments", options: options.department_id, value: f.department_id },
    { key: "designation_id", label: "Designations", options: options.designation_id, value: f.designation_id },
    { key: "user_id", label: "Employees", options: options.user_id, value: f.user_id },
    { key: "skill_id", label: "Skills", options: options.skill_id, value: f.skill_id },
  ].filter((x) => x.options.length || x.value);

  return (
    <div className="space-y-5">
      <Hero3D title={`${greeting()}, ${me?.user.full_name?.split(" ")[0] ?? ""}`}
        text={<>How {team ? "your team is" : "your employees are"} doing in their examinations.{o && ` Updated ${fmtDateTime(o.generated_at, { dateStyle: undefined })}.`}</>}
        actions={<>
          <Button variant="secondary" onClick={() => home.refetch()} aria-label="Refresh dashboard"><RefreshCw aria-hidden className={cn("h-4 w-4", home.isFetching && "animate-spin")} /> Refresh</Button>
          {can("assessments.manage") && <Button asChild><Link to="/admin/exams/create"><ClipboardCheck aria-hidden className="h-4 w-4" /> Create Examination</Link></Button>}
        </>}
        ring={results ? { value: s?.kpis.completion_rate, label: "examinations completed" } : { value: home.data?.analytics?.kpis.average_percent, label: "average score" }}
        facts={o?.sessions ? [{ label: "open now", value: o.sessions.running.length, to: "/admin/exams/calendar" }, { label: "in the next 14 days", value: o.sessions.upcoming.length, to: "/admin/exams/calendar" }] : []} />

      {can("registrations.approve") && <PendingRegistrationsCard />}
      {!team && (can("org.manage") || can("settings.manage")) && needsSetup(setup.data) && setup.data && <SetupChecklist status={setup.data} />}
      {onboards && <OnboardingPanel />}
      {!empty && <>
        <FilterBar filters={defs} onChange={(key, v) => setF({ [key]: v })}
          onClear={() => setF({ department_id: undefined, designation_id: undefined, user_id: undefined, skill_id: undefined })}
          leading={<RangeChips value={range.kind} onChange={range.setKind} start={range.start} end={range.end} onDates={range.setDates} kinds={["month", "quarter", "custom"]} />} />
        {home.error ? <ErrorBox error={home.error} onRetry={() => home.refetch()} />
          : results ? <Figures s={s} o={o} loading={home.isLoading} filters={filters} canBuild={can("assessments.manage")} />
            : <Basics k={home.data?.analytics?.kpis} o={o} loading={home.isLoading} />}
      </>}
    </div>
  );
}

function Figures({ s, o, loading, filters, canBuild }: { s?: Summary; o?: Overview; loading: boolean; filters: Filters; canBuild: boolean }) {
  const k = s?.kpis;
  const weekly = (s?.weekly ?? []).map((w) => ({ ...w, open: openOf(w) }));
  const scored = weekly.filter((w) => w.average != null);
  const monthly = (s?.monthly ?? []).map((m) => ({ ...m, rate: completionOf(m) }));
  const first = monthly.findIndex((m) => m.rate != null);
  const months = first < 0 ? [] : monthly.slice(first);
  const flagWeeks = (s?.flag_weeks ?? []).map((w) => ({ ...w, waiting: w.raised - w.reviewed }));
  const depts = (s?.departments ?? []).filter((d) => d.average != null).sort((a, b) => b.average! - a.average!);
  const all = s ? Object.values(s.activity).reduce((a, b) => a + b, 0) : 0;
  const people = (extra: Record<string, string>) => `/admin/results/employees${qs({ ...filters, ...extra })}`;
  const vs = s ? ` compared with the ${s.period.days} days before` : undefined;
  const scores = (s?.distribution ?? []).reduce((n, b) => n + b.count, 0);
  const oneSkill = !!filters.skill_id;

  return <>
    <div className="grid grid-cols-2 gap-3 md:grid-cols-3 2xl:grid-cols-6">
      <KpiTile loading={loading} tone="indigo" icon={<Users />} label="Total employees" value={k?.employees ?? 0} href="/admin/people/employees" />
      <KpiTile loading={loading} tone="indigo" icon={<UserCheck />} label="Active employees" value={k?.active_employees ?? 0} href="/admin/people/employees?account=active"
        hint={k && k.employees > k.active_employees ? `${k.employees - k.active_employees} not active yet` : k ? "everyone is active" : undefined} />
      <KpiTile loading={loading} tone="indigo" icon={<ClipboardList />} label="Examinations pending" value={s ? s.activity.scheduled + s.activity.available + s.activity.in_progress : 0} href="/admin/exams/assessments"
        hint={k ? `${k.conducted} held, ${k.upcoming} still to come` : undefined} />
      <KpiTile loading={loading} tone="indigo" icon={<CheckCircle2 />} label="Examinations completed" value={s?.activity.completed ?? 0} href={people({})}
        hint={s ? `${s.activity.missed} missed` : undefined} />
      <KpiTile loading={loading} tone="indigo" icon={<Target />} label="Average score" value={pct(k?.average)} href={people({})}
        delta={change(k?.average, s?.previous.average)} deltaLabel={vs} hint={k ? `${k.evaluated} results` : undefined} />
      <KpiTile loading={loading} tone={k?.attention ? "amber" : "indigo"} icon={<AlertTriangle />} label="Need attention" value={k?.attention ?? 0}
        href={people({ status: "attention" })} hint="below 50% or 2 missed" />
    </div>

    <div className="grid grid-cols-1 gap-5 xl:grid-cols-3">
      <ChartCard className="xl:col-span-2" title="Weekly examination activity" subtitle="Examinations assigned to employees, last 12 weeks" loading={loading} empty={!weekly.some((w) => w.assigned)}
        csv={{ name: "weekly-activity", rows: weekly.map((w) => ({ week_start: w.start, assigned: w.assigned, completed: w.completed, not_finished: w.open, missed: w.missed })) }}>
        <PeriodBars data={weekly} series={OUTCOME} label="Weekly examination activity" />
      </ChartCard>
      <ToDo o={o} loading={loading} />
    </div>

    <div className="grid grid-cols-1 gap-5 xl:grid-cols-3">
      <ChartCard className="xl:col-span-2" title="Average score by week" subtitle="Evaluated examinations only, last 12 weeks" loading={loading} empty={!scored.length}
        csv={{ name: "weekly-average", rows: weekly.map((w) => ({ week_start: w.start, average: w.average, results: w.count })) }}>
        <TrendArea data={scored} x="label" y="average" label="Average score" unit="%" domain={[0, 100]} format={(v) => pct(v)} height={240} />
      </ChartCard>
      <ChartCard title="Completed and pending" subtitle={`${all} examinations in this period`} loading={loading} empty={!all}
        csv={{ name: "examination-status", rows: Object.entries(s?.activity ?? {}).map(([status, count]) => ({ status, count })) }}>
        {s && <StatusSplit parts={[
          { label: "Completed", value: s.activity.completed, tone: "good" }, { label: "In progress", value: s.activity.in_progress, tone: "open" },
          { label: "Not started", value: s.activity.scheduled + s.activity.available, tone: "open" }, { label: "Missed", value: s.activity.missed, tone: "look" }]} />}
      </ChartCard>
    </div>

    <div className="grid grid-cols-1 gap-5 xl:grid-cols-3">
      <ChartCard className="xl:col-span-2" title="Score distribution" subtitle="Results in this period, by score" loading={loading} empty={!scores} csv={{ name: "score-distribution", rows: s?.distribution ?? [] }}>
        <DistributionBars data={s?.distribution ?? []} x="label" y="count" label="Results" height={240} />
      </ChartCard>
      <ChartCard title="Passed and failed" subtitle="Evaluated examinations in this period" loading={loading} empty={!s || !(s.pass_fail.passed + s.pass_fail.failed)} csv={{ name: "passed-failed", rows: s ? [s.pass_fail] : [] }}>
        {s && <Donut data={[{ label: "Passed", value: s.pass_fail.passed }, { label: "Failed", value: s.pass_fail.failed }]} centerLabel="results" size={184} />}
      </ChartCard>
    </div>

    <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
      <ChartCard title="Monthly examination completion" subtitle="Share completed of the examinations whose time is over" loading={loading} empty={!months.length || oneSkill}
        emptyText={oneSkill ? "Completion is counted per examination, not per skill." : undefined}
        csv={{ name: "monthly-completion", rows: monthly.map((m) => ({ month: m.label, completed: m.completed, missed: m.missed, completion_percent: m.rate })) }}>
        <PeriodBars data={months} series={[{ key: "rate", label: "Completed", tone: "good" }]} label="Monthly examination completion" unit="%" max={100} height={220} />
      </ChartCard>
      <ChartCard title="Employee progress" subtitle="Each person against their own last month with a result" loading={loading} empty={!s?.progress.some((p) => p.improved + p.steady + p.fell)}
        emptyText="Appears once employees have results in two different months." csv={{ name: "employee-progress", rows: s?.progress ?? [] }}>
        <PeriodBars data={s?.progress ?? []} series={PROGRESS} label="Employees who improved, stayed level or fell" height={196} />
      </ChartCard>
      <ChartCard title="Department performance" subtitle="Average score in this period" loading={loading} empty={!depts.length} csv={{ name: "department-performance", rows: s?.departments ?? [] }}>
        <SkillBars items={depts.slice(0, 8).map((d) => ({ id: d.department, name: d.department, percent: d.average, hint: `${d.evaluated} result${d.evaluated === 1 ? "" : "s"}${d.completion == null || oneSkill ? "" : ` · ${d.completion}% completed`}` }))} />
      </ChartCard>
      <ChartCard title="Skill levels in examinations" subtitle="Employees by their average score on each skill" loading={loading} empty={!s?.skills.length} csv={{ name: "skill-levels", rows: s?.skills ?? [] }}>
        <SkillBands skills={s?.skills ?? []} />
      </ChartCard>
    </div>

    <EmployeeTable filters={filters} />

    <div className={cn("grid grid-cols-1 gap-5", s?.flag_weeks !== null && "xl:grid-cols-2")}>
      {s?.flag_weeks !== null && (
        <ChartCard title="Integrity flags and reviews" subtitle="Signals for a person to look at, not proof of misconduct" loading={loading} empty={!flagWeeks.some((w) => w.raised)} emptyText="No flags in the last 12 weeks."
          actions={<Link to="/admin/security/incidents" className="text-xs font-semibold text-accent-700 hover:underline">Open incidents</Link>}
          csv={{ name: "integrity-flags", rows: flagWeeks.map((w) => ({ week_start: w.start, raised: w.raised, reviewed: w.reviewed, waiting: w.waiting })) }}>
          <PeriodBars data={flagWeeks} series={FLAGS} label="Integrity flags by week" height={196} />
        </ChartCard>
      )}
      <Upcoming o={o} loading={loading} canBuild={canBuild} />
    </div>
  </>;
}

/** Everything waiting for a decision, in one list. Independent of the filters. */
function ToDo({ o, loading }: { o?: Overview; loading: boolean }) {
  const { can } = useAuth();
  const onb = useOnboarding(can("onboarding.manage") || can("onboarding.approve")).data;
  const auto = useQuery({ queryKey: ["assessment-automation", "overview"], queryFn: () => get<Automation>("/assessment-automation/overview"), enabled: can("assessments.manage"), refetchInterval: 60_000 }).data;
  if (loading) return <SkeletonCard lines={6} />;
  const st = onb?.counts.stages ?? {};
  const mine = [
    { key: "invite_failed", title: "Invitations that were not delivered", count: st.invite_failed ?? 0, link: "/admin/onboarding?group=failed", urgent: true },
    { key: "account_failed", title: "Accounts that could not be created", count: st.account_failed ?? 0, link: "/admin/onboarding?group=failed", urgent: true },
    { key: "short", title: "Prepared examinations that are not ready", count: (auto?.short ?? 0) + (auto?.failed ?? 0), link: "/admin/exams/automation?view=prepared", urgent: true },
    { key: "approval", title: "New employees waiting for approval", count: onb?.counts.approval ?? 0, link: "/admin/onboarding?group=approval", urgent: false },
    { key: "runs", title: "Prepared examinations waiting for approval", count: auto?.needs_approval ?? 0, link: "/admin/exams/automation?view=prepared", urgent: false },
    { key: "unread", title: "Resumes that could not be read", count: st.failed ?? 0, link: "/admin/onboarding?group=failed", urgent: false },
    { key: "missing", title: "New employees with missing details", count: onb?.incomplete ?? 0, link: "/admin/onboarding?missing=true", urgent: false },
    { key: "unmatched", title: "Resume skills not in the catalogue", count: onb?.unmatched_skills ?? 0, link: "/admin/onboarding?group=review", urgent: false },
  ].filter((x) => x.count > 0);
  const items = [
    ...mine,
    ...(o?.attention ?? []).map((a) => ({ key: a.key, title: a.title, count: a.count, link: a.link, urgent: a.severity === "high" })),
    ...Object.entries(o?.reviews ?? {}).filter(([, r]) => r.count > 0).map(([key, r]) => ({ key, title: REVIEW_LABELS[key] ?? key, count: r.count, link: r.link, urgent: false })),
  ].sort((a, b) => Number(b.urgent) - Number(a.urgent));
  return (
    <Card className="flex flex-col">
      <CardHeader title="Waiting for you" description="Open problems and decisions, most urgent first." />
      {!items.length ? <EmptyState icon={<CheckCircle2 />} title="Nothing is waiting" description="New reviews and problems appear here." /> : (
        <ul className="divide-y divide-slate-100">
          {items.slice(0, 9).map((i) => (
            <li key={i.key}><Link to={i.link} className="flex items-center gap-3 px-5 py-3 text-sm transition-colors hover:bg-slate-50">
              <AlertTriangle aria-hidden className={cn("h-4 w-4 shrink-0", i.urgent ? "text-red-600" : "text-amber-600")} />
              <span className="min-w-0 flex-1 text-slate-800">{i.title}{i.urgent && <span className="ml-1.5 text-xs font-semibold text-red-700">Urgent</span>}</span>
              <b className="tabular-nums text-slate-900">{i.count}</b>
            </Link></li>
          ))}
        </ul>
      )}
    </Card>
  );
}

function Upcoming({ o, loading, canBuild }: { o?: Overview; loading: boolean; canBuild: boolean }) {
  if (loading) return <SkeletonCard lines={5} />;
  if (!o?.sessions) return null;
  const rows = [...o.sessions.running.map((x) => ({ ...x, now: true })), ...o.sessions.upcoming.map((x) => ({ ...x, now: false }))].slice(0, 5);
  return (
    <Card>
      <CardHeader title="Running and upcoming examinations" description="Open now, then the next 14 days."
        actions={<Link to="/admin/exams/calendar" className="text-xs font-semibold text-accent-700 hover:underline">Examination Calendar</Link>} />
      {!rows.length ? <EmptyState icon={<CalendarClock />} title="No examinations in the next 14 days" description={canBuild ? "Create an examination to schedule one." : undefined} /> : (
        <ul className="divide-y divide-slate-100">
          {rows.map((x) => (
            <li key={x.instance_id}><Link to={x.link} className="flex items-center gap-3 px-5 py-3 text-sm transition-colors hover:bg-slate-50">
              <span className="min-w-0 flex-1"><span className="block truncate font-medium text-slate-900">{x.assessment}</span>
                <span className="block text-xs text-slate-500">{x.now ? `Open now, closes ${fmtDateTime(x.closes_at)}` : `Opens ${fmtDateTime(x.opens_at)}`}</span></span>
              <span className="shrink-0 text-right text-xs text-slate-500"><b className="block text-sm tabular-nums text-slate-900">{x.completed} of {x.assigned}</b>completed</span>
            </Link></li>
          ))}
        </ul>
      )}
    </Card>
  );
}

/** For people who may see employees but not their results. */
function Basics({ k, o, loading }: { k?: BasicKpis; o?: Overview; loading: boolean }) {
  return <>
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
      <KpiTile loading={loading} tone="indigo" icon={<Users />} label="Employees" value={k?.employees ?? 0} hint={k ? `${k.active_employees} active` : undefined} href="/admin/people/employees" />
      <KpiTile loading={loading} tone="indigo" icon={<CheckCircle2 />} label="Examinations completed" value={k?.completed ?? 0} />
      <KpiTile loading={loading} tone="indigo" icon={<Target />} label="Average score" value={pct(k?.average_percent)} />
      <KpiTile loading={loading} tone="indigo" icon={<FileSearch />} label="Waiting for review" value={k?.pending_reviews ?? 0} href="/admin/results/review" />
    </div>
    <div className="grid grid-cols-1 gap-5 xl:grid-cols-3">
      <div className="xl:col-span-2">{o ? <PeopleAttentionCard items={o.people_attention} total={o.people_attention_total} /> : <SkeletonCard lines={6} />}</div>
      <ToDo o={o} loading={loading} />
    </div>
    {o && <div className="grid grid-cols-1 gap-5 xl:grid-cols-2"><SkillGapsCard items={o.skill_gaps} /><DepartmentGapsCard items={o.departments_with_gaps} /></div>}
  </>;
}
