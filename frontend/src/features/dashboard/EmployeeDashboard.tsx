/**
 * Employee dashboard (design 2026-12-07): personal marks and growth. Tiles, marks over time with the pass mark and
 * average, skills with their change, learning progress, monthly results, what to do now, recent activity and simple
 * notices about recorded exam events. Only results the employee may already see are used.
 */
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { ArrowRight, Award, BookOpen, CalendarClock, CheckCircle2, ClipboardCheck, GraduationCap, Info, ListTodo, PlayCircle, ShieldCheck, Target, TrendingUp, XCircle } from "lucide-react";
import type { ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Bar, CartesianGrid, ComposedChart, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { ChartLegend, tooltipStyle } from "@/components/charts";
import { ChartCard, DonutCard, KpiTile, MarksChart, RangeChips, SkillBars, useDateRange } from "@/components/dashboard";
import { Badge, Button, Card, CardHeader, EmptyState, ErrorBox, SkeletonText } from "@/components/ui";
import { get } from "@/services/api-client";
import { MyProgress } from "./MyProgress";
import { MyExpertiseCard } from "@/features/expertise/Expertise";
import { useAuth } from "@/contexts/AuthContext";
import { CHART_TOKENS, chartMotion } from "@/styles/tokens";
import { cn, fmtDate, fmtDateTime } from "@/utils";
import { Countdown } from "@/components/shared/Countdown";
import { monthLabel } from "@/components/shared/performance";
import { flagNoticeText, learningSlices, personalApi, skillExtremes, trendLabel, type MonthRow } from "./personal";

function greeting() {
  const h = new Date().getHours();
  return h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
}

const pct = (v: number | null | undefined) => (v == null ? "—" : `${Math.round(v * 10) / 10}%`);

type Todo = { key: string; sort: number; icon: ReactNode; title: string; detail: ReactNode; action: ReactNode; urgent?: boolean };

export default function MyDashboard() {
  const { me } = useAuth();
  const nav = useNavigate();
  const range = useDateRange("all");
  const r = { start: range.start, end: range.end };
  const summary = useQuery({ queryKey: ["my-perf-summary"], queryFn: personalApi.summary });
  const marks = useQuery({ queryKey: ["my-perf-marks", r], queryFn: () => personalApi.marks(r) });
  const skills = useQuery({ queryKey: ["my-perf-skills", r], queryFn: () => personalApi.skills(r) });
  const monthly = useQuery({ queryKey: ["my-perf-monthly"], queryFn: () => personalApi.monthly(6) });
  const flags = useQuery({ queryKey: ["my-flags"], queryFn: personalApi.flags });
  const assess = useQuery({ queryKey: ["my-assessments"], queryFn: () => get<any>("/my/assessments") });
  const learning = useQuery({ queryKey: ["my-learning"], queryFn: () => get<any>("/my/learning") });
  const plans = useQuery({ queryKey: ["my-development"], queryFn: () => get<any[]>("/my/development") });
  const activity = useInfiniteQuery({
    queryKey: ["my-activity"], initialPageParam: 1,
    queryFn: ({ pageParam }) => personalApi.activity(pageParam as number, 8),
    getNextPageParam: (last) => (last.has_more ? last.page + 1 : undefined),
  });

  const s = summary.data;
  const serverNow = assess.data?.server_now;
  const items: any[] = assess.data?.items ?? [];
  const todos: Todo[] = [];
  for (const a of items) {
    if (a.phase === "active") {
      todos.push({ key: `a${a.assignment_id}`, sort: 0, urgent: true, icon: <PlayCircle />, title: a.name,
        detail: <>In progress · closes {fmtDateTime(a.closes_at)}</>,
        action: <Button size="sm" asChild><Link to={`/exam/${a.instance_id}`}>Resume</Link></Button> });
    } else if (a.phase === "open") {
      todos.push({ key: `a${a.assignment_id}`, sort: 1, urgent: true, icon: <ClipboardCheck />, title: a.name,
        detail: <>Open now · <Countdown to={a.closes_at} serverNow={serverNow} prefix="closes in" done="closing" /> · {a.duration_minutes} min</>,
        action: <Button size="sm" asChild><Link to={`/exam/${a.instance_id}`}>Start</Link></Button> });
    } else if (a.phase === "upcoming") {
      todos.push({ key: `a${a.assignment_id}`, sort: 3 + Date.parse(a.opens_at) / 1e13, icon: <CalendarClock />, title: a.name,
        detail: <><Countdown to={a.opens_at} serverNow={serverNow} prefix="Opens in" done="Opening now" /> · {fmtDateTime(a.opens_at)} · {a.duration_minutes} min</>,
        action: <Button size="sm" variant="secondary" asChild><Link to={`/exam/${a.instance_id}`}>Details</Link></Button> });
    }
  }
  for (const m of learning.data?.items ?? []) {
    if (m.progress?.status === "completed") continue;
    todos.push({ key: `m${m.module.id}`, sort: m.overdue ? 2 : 4, urgent: m.overdue, icon: <BookOpen />, title: m.module.name,
      detail: <>{m.overdue ? <span className="font-medium text-red-700">Overdue · </span> : null}Learning module · {m.progress?.percent ?? 0}% done{m.due_date ? ` · due ${fmtDate(m.due_date)}` : ""}</>,
      action: <Button size="sm" variant="secondary" asChild><Link to={`/my/learning/${m.module.id}`}>Continue</Link></Button> });
  }
  for (const p of plans.data ?? []) {
    if (p.status !== "active") continue;
    for (const act of p.activities ?? []) {
      if (["completed", "cancelled"].includes(act.status)) continue;
      todos.push({ key: `p${act.id}`, sort: act.overdue ? 2.5 : 5, urgent: act.overdue, icon: <GraduationCap />, title: act.title,
        detail: <>{act.overdue ? <span className="font-medium text-red-700">Overdue · </span> : null}Development plan: {p.title} · {act.progress ?? 0}%{act.due_date ? ` · due ${fmtDate(act.due_date)}` : ""}</>,
        action: <Button size="sm" variant="secondary" asChild><Link to="/my/insights/development">Open</Link></Button> });
    }
  }
  todos.sort((a, b) => a.sort - b.sort);
  const loadingTodos = assess.isLoading || learning.isLoading || plans.isLoading;
  const nextExam = items.find((a) => a.phase === "active") ?? items.find((a) => a.phase === "open")
    ?? items.filter((a) => a.phase === "upcoming").sort((a, b) => Date.parse(a.opens_at) - Date.parse(b.opens_at))[0] ?? null;

  const points = marks.data?.points ?? [];
  const skillRows = skills.data ?? [];
  const ext = skillExtremes(skillRows);
  const learnItems: any[] = learning.data?.items ?? [];
  const activityItems = activity.data?.pages.flatMap((p) => p.items) ?? [];

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="eyebrow">{greeting()}, {me?.user.full_name?.split(" ")[0] ?? ""}</p>
          <h1 className="mt-1 font-display text-[24px] font-semibold tracking-tight text-slate-900">My performance</h1>
          <p className="mt-1 text-sm text-slate-500">{loadingTodos ? "Checking what is waiting for you…" : todos.length ? `${todos.length} thing${todos.length === 1 ? "" : "s"} to do.` : "You're all caught up."}</p>
        </div>
        <RangeChips value={range.kind} onChange={range.setKind} start={range.start} end={range.end} onDates={range.setDates}
          kinds={["all", "month", "quarter", "custom"]} />
      </header>

      {summary.error ? <ErrorBox error={summary.error} onRetry={() => summary.refetch()} /> : (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4 2xl:grid-cols-7">
          <KpiTile loading={summary.isLoading} tone="indigo" icon={<Target />} label="Average marks" value={pct(s?.average_percent)}
            delta={marks.data?.change ?? null} deltaLabel=" pts" hint={s?.average_marks != null ? `${s.average_marks} marks on average` : undefined} />
          <KpiTile loading={summary.isLoading} tone="violet" icon={<Award />} label="Best result" value={pct(s?.highest_percent)} />
          <KpiTile loading={summary.isLoading} tone="indigo" icon={<ClipboardCheck />} label="Assessments taken" value={s?.total_assessments ?? 0} href="/my/progress/results" />
          <KpiTile loading={summary.isLoading} tone="teal" icon={<CheckCircle2 />} label="Passed" value={s?.passed ?? 0} />
          <KpiTile loading={summary.isLoading} tone="red" icon={<XCircle />} label="Not passed" value={s?.failed ?? 0} />
          <KpiTile loading={summary.isLoading} tone="amber" icon={<CalendarClock />} label="Pending assessments" value={s?.pending_assessments ?? 0} href="/my/exams" />
          <KpiTile loading={summary.isLoading} tone="teal" icon={<BookOpen />} label="Modules completed"
            value={s ? `${s.completed_modules}/${s.total_modules}` : "—"} href="/my/learning"
            hint={s?.skill_progress != null ? `${s.skill_progress}% of required skills met` : undefined} />
        </div>
      )}

      <MyProgress />

      <div className="grid grid-cols-1 gap-5 xl:grid-cols-3">
        <ChartCard className="xl:col-span-2" title="My marks over time" loading={marks.isLoading} empty={!points.length}
          subtitle={points.length ? `${points.length} result${points.length === 1 ? "" : "s"} · ${trendLabel(marks.data?.change)}` : undefined}
          emptyText="Your marks appear here once a result is released to you."
          csv={{ name: "my-marks", rows: points.map((p) => ({ assessment: p.assessment, date: p.at, marks: p.score, max: p.max_score, percent: p.percent, pass_mark: p.pass_percent, passed: p.passed })) }}>
          {marks.error ? <ErrorBox error={marks.error} /> : <MarksChart points={points} average={marks.data?.average} onPointClick={(p) => nav(`/my/results/${p.attempt_id}`)} />}
        </ChartCard>
        <ChartCard title="Skills" subtitle="Latest result per skill and the change since your first" loading={skills.isLoading} empty={!skillRows.length}
          emptyText="Skill scores appear after your first released result."
          actions={<Link to="/my/insights/skills" className="text-xs font-semibold text-accent-700 hover:underline">All skills</Link>}
          csv={{ name: "my-skills", rows: skillRows.map((x) => ({ skill: x.skill, first: x.first, latest: x.latest, change: x.change, results: x.attempts })) }}>
          {(ext.strongest || ext.weakest) && (
            <div className="mb-3 flex flex-wrap gap-1.5 text-xs">
              {ext.strongest && <Badge tone="green">Strongest: {ext.strongest}</Badge>}
              {ext.weakest && <Badge tone="amber">Focus on: {ext.weakest}</Badge>}
            </div>
          )}
          <SkillBars items={skillRows.slice(0, 8).map((x) => ({ id: x.skill_id, name: x.skill, percent: x.latest, change: x.attempts > 1 ? x.change : null }))} />
        </ChartCard>
      </div>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2 xl:grid-cols-3">
        <DonutCard title="Learning progress" subtitle={learnItems.length ? `${learnItems.length} assigned module${learnItems.length === 1 ? "" : "s"}` : undefined}
          data={learningSlices(learnItems)} centerLabel="modules" loading={learning.isLoading} csvName="my-learning"
          emptyText="No learning modules are assigned to you yet." />
        <ChartCard title="Monthly results" subtitle="Completed and passed assessments, last 6 months" loading={monthly.isLoading}
          empty={!(monthly.data ?? []).some((m) => m.completed)} emptyText="No completed assessments in the last 6 months."
          csv={{ name: "my-monthly-results", rows: (monthly.data ?? []).map((m) => ({ ...m })) }}>
          <MonthlyChart rows={monthly.data ?? []} />
        </ChartCard>
        <NextExamCard exam={nextExam} serverNow={serverNow} loading={assess.isLoading} />
      </div>

      <div className="grid grid-cols-1 gap-5 xl:grid-cols-3">
        <Card className="xl:col-span-2">
          <CardHeader icon={<ListTodo />} title="What to do now" description="Open assessments first, then overdue items and what is coming up." />
          {loadingTodos ? <div className="p-5"><SkeletonText lines={5} /></div> : assess.error ? <div className="p-4"><ErrorBox error={assess.error} /></div> : !todos.length ? (
            <div className="flex items-center gap-2 px-5 py-6 text-sm" style={{ color: "var(--accent-teal)" }}><CheckCircle2 className="h-4 w-4" /> Nothing waiting: no open assessments, pending learning or development activities.</div>
          ) : (
            <ul className="divide-y divide-slate-100">
              {todos.slice(0, 8).map((t) => (
                <li key={t.key} className="flex flex-wrap items-center gap-3 px-5 py-3 transition-colors hover:bg-slate-50">
                  <span className={cn("grid h-9 w-9 shrink-0 place-items-center rounded-lg [&_svg]:h-4 [&_svg]:w-4", t.urgent ? "bg-accent-600 text-white" : "bg-slate-100 text-slate-600")} aria-hidden>{t.icon}</span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm font-medium text-slate-900">{t.title}</span>
                    <span className="block text-xs text-slate-500">{t.detail}</span>
                  </span>
                  {t.action}
                </li>
              ))}
            </ul>
          )}
          {todos.length > 8 && <p className="border-t border-slate-100 px-5 py-2 text-xs text-slate-500">Showing 8 of {todos.length}. <Link className="text-accent-700 hover:underline" to="/my/exams">All assessments</Link> · <Link className="text-accent-700 hover:underline" to="/my/learning">All learning</Link></p>}
        </Card>

        <Card className="flex flex-col">
          <CardHeader icon={<TrendingUp />} title="Recent activity" />
          {activity.isLoading ? <div className="p-5"><SkeletonText lines={5} /></div> : activity.error ? <div className="p-4"><ErrorBox error={activity.error} /></div> : !activityItems.length ? (
            <EmptyState title="No activity yet" description="Assignments, attempts and results show up here." />
          ) : (
            <ol className="flex-1 space-y-0.5 px-3 py-2">
              {activityItems.map((a) => (
                <li key={a.id}>
                  <Link to={a.link ?? "#"} className="flex items-start gap-3 rounded-lg px-2 py-2 hover:bg-slate-50">
                    <span aria-hidden className="mt-1.5 h-2 w-2 shrink-0 rounded-full" style={{ background: "var(--accent-indigo)" }} />
                    <span className="min-w-0 flex-1">
                      <span className="block text-[13px] text-slate-800">{a.title}</span>
                      <span className="block text-[11px] text-slate-500">{fmtDateTime(a.at)}</span>
                    </span>
                  </Link>
                </li>
              ))}
            </ol>
          )}
          {activity.hasNextPage && (
            <div className="border-t border-slate-100 p-2 text-center">
              <Button variant="ghost" size="sm" onClick={() => activity.fetchNextPage()} disabled={activity.isFetchingNextPage}>
                {activity.isFetchingNextPage ? "Loading…" : "Load more"}
              </Button>
            </div>
          )}
        </Card>
      </div>

      <MyExpertiseCard />

      {(flags.data ?? []).length > 0 && (
        <Card>
          <CardHeader icon={<ShieldCheck />} title="Exam notices"
            description="Events recorded by exam monitoring during your attempts, and where their review stands. A recorded event is not a finding." />
          <ul className="divide-y divide-slate-100">
            {flags.data!.map((n) => (
              <li key={n.attempt_id} className="flex items-start gap-3 px-5 py-3 text-sm">
                <Info aria-hidden className="mt-0.5 h-4 w-4 shrink-0 text-slate-400" />
                <span className="min-w-0 flex-1 text-slate-700">{flagNoticeText(n)}</span>
                <span className="shrink-0 text-xs text-slate-500">{fmtDate(n.at)}</span>
              </li>
            ))}
          </ul>
        </Card>
      )}
    </div>
  );
}

function MonthlyChart({ rows }: { rows: MonthRow[] }) {
  const data = rows.map((m) => ({ ...m, label: monthLabel(m.month).split(" ")[0] }));
  return (
    <div>
      <ResponsiveContainer width="100%" height={200}>
        <ComposedChart data={data} margin={{ top: 8, right: 0, left: -24, bottom: 0 }}>
          <CartesianGrid stroke={CHART_TOKENS.grid} vertical={false} />
          <XAxis dataKey="label" tick={{ fontSize: 11, fill: "var(--mut)" }} tickLine={false} axisLine={false} />
          <YAxis yAxisId="n" allowDecimals={false} tick={{ fontSize: 11, fill: "var(--mut)" }} tickLine={false} axisLine={false} />
          <YAxis yAxisId="p" orientation="right" domain={[0, 100]} hide />
          <Tooltip {...tooltipStyle} formatter={(v: any, name: any) => (name === "Pass rate" ? [v == null ? "—" : `${v}%`, name] : [v, name])} />
          <Bar yAxisId="n" dataKey="completed" name="Completed" fill="var(--accent-indigo)" radius={[6, 6, 0, 0]} maxBarSize={22} {...chartMotion()} />
          <Bar yAxisId="n" dataKey="passed" name="Passed" fill="var(--accent-teal)" radius={[6, 6, 0, 0]} maxBarSize={22} {...chartMotion()} />
          <Line yAxisId="p" dataKey="pass_rate" name="Pass rate" stroke="var(--accent-amber)" strokeWidth={2} dot={{ r: 3 }} connectNulls {...chartMotion()} />
        </ComposedChart>
      </ResponsiveContainer>
      <ChartLegend className="mt-1 justify-center" items={[
        { label: "Completed", color: "var(--accent-indigo)" }, { label: "Passed", color: "var(--accent-teal)" }, { label: "Pass rate", color: "var(--accent-amber)" },
      ]} />
    </div>
  );
}

/** The exam to act on next: in progress, open now, or the earliest upcoming one. */
function NextExamCard({ exam, serverNow, loading }: { exam: any | null; serverNow?: string; loading: boolean }) {
  const live = exam && (exam.phase === "active" || exam.phase === "open");
  return (
    <Card className="flex flex-col">
      <CardHeader icon={<CalendarClock />} title="Next exam" actions={<Link to="/my/exams" className="inline-flex items-center gap-1 text-xs font-semibold text-accent-700 hover:underline">All exams <ArrowRight className="h-3 w-3" aria-hidden /></Link>} />
      {loading ? <div className="p-5"><SkeletonText lines={4} /></div> : !exam ? (
        <EmptyState icon={<CalendarClock />} title="Nothing scheduled" description="New exams appear here as soon as they are assigned to you." />
      ) : (
        <div className="flex flex-1 flex-col p-5 animate-fade-in">
          <div className="flex items-center gap-2">
            {live ? <Badge tone="green" className="gap-1.5"><span aria-hidden className="h-1.5 w-1.5 animate-pulse rounded-full bg-current" />{exam.phase === "active" ? "In progress" : "Open now"}</Badge>
              : <Badge tone="blue">Upcoming</Badge>}
            {exam.duration_minutes ? <span className="text-xs text-slate-500">{exam.duration_minutes} min</span> : null}
          </div>
          <h3 className="mt-3 font-display text-lg font-semibold leading-snug tracking-tight text-slate-900">{exam.name}</h3>
          <dl className="mt-3 space-y-1.5 text-sm">
            <div className="flex justify-between gap-3"><dt className="text-slate-500">{live ? "Closes" : "Opens"}</dt><dd className="text-right font-medium text-slate-800">{fmtDateTime(live ? exam.closes_at : exam.opens_at)}</dd></div>
            <div className="flex justify-between gap-3"><dt className="text-slate-500">Countdown</dt>
              <dd className="text-right font-medium tabular-nums text-slate-800">
                {live ? <Countdown to={exam.closes_at} serverNow={serverNow} prefix="closes in" done="closing" /> : <Countdown to={exam.opens_at} serverNow={serverNow} prefix="opens in" done="opening now" />}
              </dd>
            </div>
          </dl>
          <div className="mt-auto pt-5">
            <Button className="w-full" variant={live ? "primary" : "secondary"} asChild>
              <Link to={`/exam/${exam.instance_id}`}>{exam.phase === "active" ? "Resume exam" : live ? "Start exam" : "View details"}</Link>
            </Button>
          </div>
        </div>
      )}
    </Card>
  );
}

