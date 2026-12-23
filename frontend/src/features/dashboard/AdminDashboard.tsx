/**
 * Admin and manager dashboard (design 2026-12-07): organisation-wide performance and flagged activity, within the
 * caller's scope. Filters (date range, department, designation, employee, module, assessment) live in the address
 * bar; the whole first screen comes from one request (GET /dashboard/home); charts can be exported as CSV and drill
 * down to the underlying list. Most important first: four key figures, the score trend beside what needs attention,
 * examination activity beside what is coming up, then the detail: one tabbed Breakdown card (departments, skills,
 * people, modules, participation, daily activity) beside recent activity, then People & skills.
 * No figure is invented: an empty series shows a plain message.
 */
import { MetaChip, Timeline } from "@/components/shared/Timeline";
import { PendingRegistrationsCard } from "@/features/employees/PendingRegistrations";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Activity, CheckCircle2, ClipboardCheck, FileSearch, RefreshCw, Target, Users } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Area, AreaChart, CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { ActivityHeatmap, ChartLegend, tooltipStyle } from "@/components/charts";
import { ChartCard, DonutCard, FilterBar, KpiTile, RangeChips, SkillBars, useDateRange, useUrlFilters, type FilterDef } from "@/components/dashboard";
import { Card, CardHeader, CountUp, EmptyState, ErrorBox, Section, SkeletonCard, SkeletonText } from "@/components/ui";
import { get } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { CHART_TOKENS, chartMotion } from "@/styles/tokens";
import { cn, fmtDateTime } from "@/utils";
import { monthLabel } from "@/components/shared/performance";
import { useSetupStatus } from "@/features/setup/api";
import { isEmptyOrganisation, needsSetup } from "@/features/setup/model";
import { SetupChecklist } from "./SetupChecklist";
import { ExamPulse, type Summary } from "./ExamPulse";
import { analyticsQuery, peopleSplit, type Analytics, type Filters } from "./orgAnalytics";
import type { ActivityPage } from "./personal";
import {
  AttentionList, DepartmentGapsCard, ImprovingCard, PeopleAttentionCard, ReviewsCard, SessionsCard, SkillGapsCard, type Overview as OverviewData,
} from "./parts";

/** GET /dashboard/home: a section the caller may not see is null. */
type Home = { overview: OverviewData | null; analytics: Analytics | null; activity: ActivityPage | null; summary: Summary | null };

const RING = 2 * Math.PI * 74;  // circumference of the average ring in the header

function greeting() {
  const h = new Date().getHours();
  return h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
}
const pct = (v: number | null | undefined) => (v == null ? "—" : `${Math.round(v * 10) / 10}%`);
const tick = { fontSize: 11, fill: "var(--mut)" };
const asList = (x: any): any[] => (Array.isArray(x) ? x : x?.items ?? []);

/** Picker options from the existing list endpoints; each is already limited to what the caller may see. */
function useFilterOptions(can: (p: string) => boolean) {
  const opt = { staleTime: 5 * 60_000, retry: false } as const;
  const depts = useQuery({ queryKey: ["opt-departments"], queryFn: () => get<any>("/departments"), ...opt });
  const desigs = useQuery({ queryKey: ["opt-designations"], queryFn: () => get<any>("/designations"), ...opt });
  const people = useQuery({ queryKey: ["opt-employees"], queryFn: () => get<any[]>("/employees/options"), ...opt });
  const modules = useQuery({ queryKey: ["opt-modules"], queryFn: () => get<any>("/modules?page_size=200"), ...opt });
  const assess = useQuery({ queryKey: ["opt-assessments"], queryFn: () => get<any>("/assessments?page_size=200&internal=true"), ...opt,
    enabled: can("assessments.manage") || can("assessments.results") });
  const o = (rows: any[], label: (r: any) => string) => rows.map((r) => ({ value: String(r.id), label: label(r) }))
    .sort((a, b) => a.label.localeCompare(b.label));
  return {
    department_id: o(asList(depts.data), (r) => r.name), designation_id: o(asList(desigs.data), (r) => r.name),
    user_id: o(asList(people.data), (r) => r.full_name), module_id: o(asList(modules.data), (r) => r.name),
    assessment_id: o(asList(assess.data), (r) => r.name),
  };
}

export default function Overview() {
  const { me, can } = useAuth();
  const qc = useQueryClient();
  const range = useDateRange("quarter");
  const [f, setF] = useUrlFilters(["department_id", "designation_id", "user_id", "module_id", "assessment_id"] as const);
  const filters: Filters = { ...f, start: range.start, end: range.end };
  // One request for the whole first screen (it was four): overview, analytics, recent activity and the examination summary.
  const home = useQuery({ queryKey: ["dashboard-home", filters], queryFn: () => get<Home>(`/dashboard/home${analyticsQuery(filters)}`),
    placeholderData: (p) => p, refetchInterval: 60_000 });
  const section = <T,>(data: T | null | undefined) => ({ data: data ?? undefined, isLoading: home.isLoading, isFetching: home.isFetching, error: home.error, refetch: () => home.refetch() });
  const ov = section(home.data?.overview);
  const d = ov.data;
  const team = d?.scope === "team";
  const setup = useSetupStatus(!team);
  const showChecklist = !team && needsSetup(setup.data);
  const empty = !team && isEmptyOrganisation(setup.data);

  const an = section(home.data?.analytics);
  const feed = section(home.data?.activity);
  const options = useFilterOptions(can);
  const defs: FilterDef[] = [
    { key: "department_id", label: "Departments", options: options.department_id, value: f.department_id },
    { key: "designation_id", label: "Designations", options: options.designation_id, value: f.designation_id },
    { key: "user_id", label: "Employees", options: options.user_id, value: f.user_id },
    { key: "module_id", label: "Modules", options: options.module_id, value: f.module_id },
    { key: "assessment_id", label: "Assessments", options: options.assessment_id, value: f.assessment_id },
  ].filter((x) => x.options.length || x.value);

  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["dashboard-home"] });
  };
  const a = an.data;
  const k = a?.kpis;
  const loading = an.isLoading;
  const people = peopleSplit(a?.employees);
  // The examination figures need results access; without it the dashboard keeps its four basic figures.
  const pulse = can("reports.view") || can("assessments.results");
  const summary = section(home.data?.summary);
  const sum = pulse && !empty ? summary.data : undefined;
  const live = sum?.activity.in_progress ?? 0;
  const heroAvg = pulse ? sum?.kpis.average : k?.average_percent;
  const waiting = d ? Object.values(d.reviews ?? {}).reduce((n, r) => n + (r?.count ?? 0), 0) : 0;
  const weekday = new Date().toLocaleDateString(undefined, { weekday: "long" });

  return (
    <div className="dash space-y-4">
      <header className="hero flex flex-wrap items-center justify-between gap-6 px-6 py-6 sm:px-8 sm:py-7">
        <span aria-hidden className="hero-aurora" />
        <span aria-hidden className="hero-light" />
        <span aria-hidden className="hero-sweep" />
        <div className="min-w-0 max-w-xl">
          <span className="hero-pill">
            <i aria-hidden className={cn("live-dot", !live && "opacity-40 [animation:none]")} />
            {live ? `${live} examination${live === 1 ? "" : "s"} in progress` : "No examination in progress"}
          </span>
          <p className="hero-eyebrow mt-3 text-[12px] font-semibold">{weekday} overview · {a?.scope === "team" || team ? "your team" : "organisation"}</p>
          <h1 className="mt-0.5 leading-tight text-white">{greeting()}, {me?.user.full_name?.split(" ")[0]}</h1>
          <div className="mt-3 flex flex-wrap gap-1.5">
            {d ? <>
              <MetaChip icon={<Users />}>{d.employees} {d.employees === 1 ? "person" : "people"} in {team ? "your team" : "your organisation"}</MetaChip>
              {waiting ? <MetaChip icon={<FileSearch />}>{waiting} review{waiting === 1 ? "" : "s"} waiting</MetaChip> : null}
              <MetaChip icon={<RefreshCw />}>Updated {fmtDateTime(d.generated_at, { dateStyle: undefined })}</MetaChip>
            </> : <MetaChip>Loading live figures…</MetaChip>}
          </div>
          <div className="mt-4 flex flex-wrap gap-2">
            {can("assessments.manage") && <Link to="/admin/assess/create" className="hero-btn hero-btn-primary"><ClipboardCheck className="h-4 w-4" /> Create examination</Link>}
            {can("employees.manage") && <Link to="/admin/people/employees" className="hero-btn hero-btn-ghost"><Users className="h-4 w-4" /> Add employee</Link>}
            <button type="button" onClick={refresh} aria-label="Refresh dashboard" className="hero-btn hero-btn-ghost">
              <RefreshCw className={cn("h-3.5 w-3.5", (an.isFetching || ov.isFetching) && "animate-spin")} /> Refresh
            </button>
          </div>
        </div>
        <div className="flex flex-col items-center">
          <div className="hero-ring">
            <svg viewBox="0 0 168 168" aria-hidden>
              <defs><linearGradient id="hero-ring-g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#9db4fa" /><stop offset="1" stopColor="#5eead4" /></linearGradient></defs>
              <circle className="track" cx="84" cy="84" r="74" />
              {heroAvg != null && <circle key={heroAvg} className="value" cx="84" cy="84" r="74"
                style={{ ["--C" as any]: RING, strokeDasharray: `${(Math.max(0, Math.min(100, heroAvg)) / 100) * RING} ${RING}` }} />}
            </svg>
            <div className="figure text-[40px] leading-none text-white">
              {heroAvg == null ? "—" : <CountUp value={heroAvg} decimals={Number.isInteger(heroAvg) ? 0 : 1} suffix="%" />}
            </div>
          </div>
          <p className="mt-2 text-[13px] text-white/70">{team ? "Team average" : "Organisation average"}</p>
        </div>
      </header>

      {can("registrations.approve") && <PendingRegistrationsCard />}
      {showChecklist && setup.data && <SetupChecklist status={setup.data} />}
      {!empty && (
        <>
          <FilterBar filters={defs} onChange={(key, v) => setF({ [key]: v })}
            onClear={() => setF({ department_id: undefined, designation_id: undefined, user_id: undefined, module_id: undefined, assessment_id: undefined })}
            leading={<RangeChips value={range.kind} onChange={range.setKind} start={range.start} end={range.end} onDates={range.setDates} kinds={["month", "quarter", "custom"]} />} />

          {pulse ? <ExamPulse filters={filters} q={summary}
            attention={d ? (
              <div className="space-y-4">
                {team ? <PeopleAttentionCard items={d.people_attention} total={d.people_attention_total} /> : <AttentionList items={d.attention} />}
                <ReviewsCard reviews={d.reviews} />
              </div>
            ) : <SkeletonCard lines={6} />}
            upcoming={d?.sessions ? <SessionsCard sessions={d.sessions} title="Running and upcoming examinations" /> : undefined} /> : an.error ? <ErrorBox error={an.error} onRetry={() => an.refetch()} /> : (
            <div className="pop-in grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
              <KpiTile loading={loading} tone="indigo" icon={<Users />} label="Employees" value={k?.employees ?? 0}
                hint={k ? `${k.active_employees} active` : undefined} href="/admin/people/employees" />
              <KpiTile loading={loading} tone="teal" icon={<CheckCircle2 />} label="Exams completed" value={k?.completed ?? 0} />
              <KpiTile loading={loading} tone="violet" icon={<Target />} label="Average marks" value={pct(k?.average_percent)} />
              <KpiTile loading={loading} tone="amber" icon={<FileSearch />} label="Pending reviews" value={k?.pending_reviews ?? 0} href="/admin/results/review" />
            </div>
          )}

          {!pulse && <Section id="action" title={team ? "Your team" : "Needs your attention"}
            description={team ? "People and reviews waiting on you." : "Open problems and decisions waiting on you."}>
            {ov.isLoading ? (
              <div className="grid grid-cols-1 gap-4 xl:grid-cols-3"><SkeletonCard className="xl:col-span-2" lines={4} /><SkeletonCard lines={4} /></div>
            ) : ov.error ? <ErrorBox error={ov.error} onRetry={() => ov.refetch()} /> : d && (
              <div className="grid grid-cols-1 gap-4 xl:grid-cols-3">
                <div className="xl:col-span-2">
                  {team ? <PeopleAttentionCard items={d.people_attention} total={d.people_attention_total} /> : <AttentionList items={d.attention} />}
                </div>
                <ReviewsCard reviews={d.reviews} />
              </div>
            )}
          </Section>}

          <div className="grid grid-cols-1 gap-5 xl:grid-cols-3">
            <ChartCard className="xl:col-span-2" title="Performance trend" subtitle="Average marks and pass rate by month" loading={loading}
              empty={!a?.trend.length} csv={{ name: "performance-trend", rows: (a?.trend ?? []).map((t) => ({ ...t })) }}>
              {a && <TrendChart a={a} />}
            </ChartCard>
            <DonutCard title="Pass and fail" subtitle={k ? `${k.completed} evaluated result${k.completed === 1 ? "" : "s"}` : undefined} loading={loading}
              data={a ? [{ label: "Passed", value: a.pass_fail.passed }, { label: "Not passed", value: a.pass_fail.failed }] : []}
              centerLabel="results" csvName="pass-fail" />
          </div>

          <div className="grid grid-cols-1 gap-5 xl:grid-cols-3">
            <Breakdown className="xl:col-span-2" a={a} loading={loading} people={people} />
            <Card className="flex flex-col">
              <CardHeader icon={<Activity />} title="Recent activity" actions={can("integrity.view") ? <Link to="/admin/security/incidents" className="text-xs font-semibold text-accent-700 hover:underline">Flagged activity</Link> : undefined} />
              {feed.isLoading ? <div className="p-5"><SkeletonText lines={5} /></div> : feed.error ? <div className="p-4"><ErrorBox error={feed.error} /></div> : !feed.data?.items.length ? (
                <EmptyState title="No activity" description="Nothing happened in this period for these filters." />
              ) : (
                <Timeline label="Recent activity" items={feed.data.items.map((it) => ({
                  id: it.id, title: it.title, to: it.link, time: fmtDateTime(it.at),
                  tone: it.kind === "incident_note" ? "red" as const : "indigo" as const,
                }))} />
              )}
            </Card>
          </div>

          {d && <PeopleAndSkills d={d} team={team} />}
        </>
      )}
    </div>
  );
}

/** Segmented tab control shared by the Breakdown and People & skills cards. */
function SegTabs<K extends string>({ tabs, value, onChange, label }: {
  tabs: { key: K; label: string; count?: number }[]; value: K; onChange: (k: K) => void; label: string;
}) {
  return (
    <div className="inline-flex max-w-full flex-wrap rounded-md bg-slate-100 p-0.5 text-xs font-medium" role="tablist" aria-label={label}>
      {tabs.map((v) => (
        <button key={v.key} type="button" role="tab" aria-selected={value === v.key} onClick={() => onChange(v.key)}
          className={cn("inline-flex items-center gap-1.5 rounded-[5px] px-2.5 py-1 transition-all duration-200",
            value === v.key ? "bg-white text-slate-900 shadow-sm" : "text-slate-500 hover:text-slate-800")}>
          {v.label}
          {!!v.count && <span className={cn("rounded-full px-1.5 text-[10px] tabular-nums", value === v.key ? "bg-accent-50 text-accent-700" : "bg-slate-200 text-slate-600")}>{v.count}</span>}
        </button>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------- Breakdown (one card, seven views)

type Slice = "departments" | "skills" | "top" | "support" | "modules" | "participation" | "activity";

function Breakdown({ a, loading, people, className }: { a?: Analytics; loading: boolean; people: ReturnType<typeof peopleSplit>; className?: string }) {
  const nav = useNavigate();
  const [view, setView] = useState<Slice>("departments");
  const views: Record<Slice, { label: string; subtitle: string; empty: boolean; emptyText?: string; csv: { name: string; rows: Record<string, unknown>[] }; body: () => ReactNode }> = {
    departments: {
      label: "Departments", subtitle: "Average marks, highest first · select one to open it", empty: !a?.departments.length,
      csv: { name: "departments", rows: (a?.departments ?? []).map((x) => ({ department: x.name, average_percent: x.average_percent, pass_rate: x.pass_rate, results: x.attempts })) },
      body: () => <SkillBars items={(a?.departments ?? []).slice(0, 10).map((x) => ({ id: x.id ?? "none", name: x.name, percent: x.average_percent, hint: `${x.attempts} results · ${x.pass_rate}% passed` }))}
        onClick={(x) => x.id !== "none" && nav(`/admin/departments/${x.id}`)} />,
    },
    skills: {
      label: "Skills", subtitle: "Average result per skill", empty: !a?.skills.length,
      csv: { name: "skills", rows: (a?.skills ?? []).map((x) => ({ skill: x.skill, average_percent: x.average_percent, results: x.results })) },
      body: () => <SkillBars items={(a?.skills ?? []).slice(0, 10).map((x) => ({ id: x.skill_id, name: x.skill, percent: x.average_percent, hint: `${x.results} results` }))} />,
    },
    top: {
      label: "Top performers", subtitle: "Highest average marks in this period", empty: !people.top.length,
      csv: { name: "top-performers", rows: people.top.map((x) => ({ name: x.name, average_percent: x.average_percent, results: x.attempts })) },
      body: () => <SkillBars items={people.top.map((x) => ({ id: x.user_id, name: x.name ?? "—", percent: x.average_percent, hint: `${x.attempts} results` }))}
        onClick={(x) => nav(`/admin/employees/${x.id}?tab=performance`)} />,
    },
    support: {
      label: "Needs support", subtitle: "Lowest average marks in this period", empty: !people.needs.length, emptyText: "Nobody else to show for these filters.",
      csv: { name: "needs-support", rows: people.needs.map((x) => ({ name: x.name, average_percent: x.average_percent, results: x.attempts })) },
      body: () => <SkillBars items={people.needs.map((x) => ({ id: x.user_id, name: x.name ?? "—", percent: x.average_percent, hint: `${x.attempts} results` }))}
        onClick={(x) => nav(`/admin/employees/${x.id}?tab=performance`)} />,
    },
    modules: {
      label: "Modules", subtitle: "Share of assigned people who completed each module", empty: !a?.modules.length,
      csv: { name: "module-completion", rows: (a?.modules ?? []).map((m) => ({ module: m.name, assigned: m.assigned, completed: m.completed, rate: m.rate })) },
      body: () => <SkillBars items={(a?.modules ?? []).slice(0, 10).map((m) => ({ id: m.module_id, name: m.name, percent: m.rate, hint: `${m.completed} of ${m.assigned} completed` }))}
        onClick={(m) => nav(`/admin/assess/modules/${m.id}`)} />,
    },
    participation: {
      label: "Participation", subtitle: "People invited to an exam and people who sat one, by month", empty: !(a?.participation ?? []).some((p) => p.invited),
      csv: { name: "participation", rows: (a?.participation ?? []).map((p) => ({ ...p })) },
      body: () => a && <ParticipationChart rows={a.participation} />,
    },
    activity: {
      label: "Daily activity", subtitle: "Results submitted per day", empty: !a?.heatmap.length,
      csv: { name: "exam-activity", rows: (a?.heatmap ?? []).map((h) => ({ ...h })) },
      body: () => a && <ActivityHeatmap data={a.heatmap} noun={["result", "results"]} />,
    },
  };
  const v = views[view];
  return (
    <ChartCard className={className} title="Breakdown" subtitle={v.subtitle} loading={loading} empty={v.empty} emptyText={v.emptyText} csv={v.csv}
      actions={<SegTabs label="Breakdown view" value={view} onChange={setView}
        tabs={(Object.keys(views) as Slice[]).map((key) => ({ key, label: views[key].label }))} />}>
      <div key={view} className="animate-page-in" role="tabpanel">{v.body()}</div>
    </ChartCard>
  );
}

function TrendChart({ a }: { a: Analytics }) {
  const data = a.trend.map((t) => ({ ...t, label: monthLabel(t.month) }));
  return (
    <div>
      <ResponsiveContainer width="100%" height={250}>
        <LineChart data={data} margin={{ top: 8, right: 12, left: -16, bottom: 0 }}>
          <CartesianGrid stroke={CHART_TOKENS.grid} vertical={false} />
          <XAxis dataKey="label" tick={tick} tickLine={false} axisLine={false} />
          <YAxis domain={[0, 100]} tick={tick} tickLine={false} axisLine={false} unit="%" width={48} />
          <Tooltip {...tooltipStyle} formatter={(v: any, name: any) => [v == null ? "—" : `${v}%`, name]} />
          {a.target_percent != null && <ReferenceLine y={a.target_percent} stroke="var(--accent-amber)" strokeDasharray="6 4" ifOverflow="extendDomain" />}
          <Line dataKey="average_percent" name="Average marks" stroke="var(--accent-indigo)" strokeWidth={2.5} dot={{ r: 3 }} connectNulls {...chartMotion()} />
          <Line dataKey="pass_percent" name="Pass rate" stroke="var(--accent-teal)" strokeWidth={2} dot={{ r: 3 }} {...chartMotion()} />
        </LineChart>
      </ResponsiveContainer>
      <ChartLegend className="mt-2 justify-center" items={[
        { label: "Average marks", color: "var(--accent-indigo)" }, { label: "Pass rate", color: "var(--accent-teal)" },
        ...(a.target_percent != null ? [{ label: `Target ${a.target_percent}%`, color: "var(--accent-amber)" }] : []),
      ]} />
    </div>
  );
}

function ParticipationChart({ rows }: { rows: Analytics["participation"] }) {
  const data = rows.map((r) => ({ ...r, label: monthLabel(r.month).split(" ")[0] }));
  return (
    <div>
      <ResponsiveContainer width="100%" height={220}>
        <AreaChart data={data} margin={{ top: 8, right: 8, left: -24, bottom: 0 }}>
          <defs>
            <linearGradient id="part-inv" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="var(--accent-violet)" stopOpacity={0.25} /><stop offset="100%" stopColor="var(--accent-violet)" stopOpacity={0} /></linearGradient>
            <linearGradient id="part-att" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="var(--accent-indigo)" stopOpacity={0.35} /><stop offset="100%" stopColor="var(--accent-indigo)" stopOpacity={0} /></linearGradient>
          </defs>
          <CartesianGrid stroke={CHART_TOKENS.grid} vertical={false} />
          <XAxis dataKey="label" tick={tick} tickLine={false} axisLine={false} />
          <YAxis allowDecimals={false} tick={tick} tickLine={false} axisLine={false} />
          <Tooltip {...tooltipStyle} />
          <Area dataKey="invited" name="Invited" stroke="var(--accent-violet)" fill="url(#part-inv)" strokeWidth={2} {...chartMotion()} />
          <Area dataKey="attempted" name="Sat the exam" stroke="var(--accent-indigo)" fill="url(#part-att)" strokeWidth={2} {...chartMotion()} />
        </AreaChart>
      </ResponsiveContainer>
      <ChartLegend className="mt-1 justify-center" items={[{ label: "Invited", color: "var(--accent-violet)" }, { label: "Sat the exam", color: "var(--accent-indigo)" }]} />
    </div>
  );
}

// ---------------------------------------------------------------- People & skills (one card, four views)

type View = "people" | "improving" | "skills" | "departments";

function PeopleAndSkills({ d, team }: { d: OverviewData; team: boolean }) {
  const views: { key: View; label: string; count?: number; show: boolean }[] = [
    { key: "people", label: "Need attention", count: d.people_attention_total, show: !team },
    { key: "improving", label: "Improving", count: d.improving?.length, show: true },
    { key: "skills", label: "Skill gaps", count: d.skill_gaps?.length, show: true },
    { key: "departments", label: "Department gaps", count: d.departments_with_gaps?.length, show: !team },
  ];
  const shown = views.filter((v) => v.show);
  const [view, setView] = useState<View>(shown[0].key);
  let body: ReactNode = null;
  if (view === "people") body = <PeopleAttentionCard items={d.people_attention} total={d.people_attention_total} />;
  if (view === "improving") body = <ImprovingCard items={d.improving} />;
  if (view === "skills") body = <SkillGapsCard items={d.skill_gaps} title={team ? "Important skill gaps in your team" : undefined} />;
  if (view === "departments") body = <DepartmentGapsCard items={d.departments_with_gaps} />;
  return (
    <Section id="people-skills" title="People & skills" description="Who needs support, who is improving, and where skills fall short."
      actions={<SegTabs label="People and skills view" value={view} onChange={setView} tabs={shown} />}>
      <div key={view} className="animate-page-in" role="tabpanel">{body}</div>
    </Section>
  );
}
