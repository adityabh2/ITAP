/**
 * Employee dashboard: kept simple. Four figures, what to do now beside the next exam, examinations by state with
 * weekly and monthly trends, marks over time beside recent activity, My Expertise, and simple notices about recorded
 * exam events. Skills, learning and development detail live on their own pages. Only results the employee may
 * already see are used.
 */
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { ArrowRight, Award, BookOpen, CalendarClock, CheckCircle2, ClipboardCheck, GraduationCap, Info, ListTodo, PlayCircle, ShieldCheck, Target, TrendingUp } from "lucide-react";
import type { ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ChartCard, KpiTile, MarksChart, RangeChips, useDateRange } from "@/components/dashboard";
import { Badge, Button, Card, CardHeader, CountUp, EmptyState, ErrorBox, SkeletonText } from "@/components/ui";
import { get } from "@/services/api-client";
import { MetaChip } from "@/components/shared/Timeline";
import { MyProgress } from "./MyProgress";
import { MyExpertiseCard } from "@/features/expertise/Expertise";
import { useAuth } from "@/contexts/AuthContext";
import { cn, fmtDate, fmtDateTime } from "@/utils";
import { Countdown } from "@/components/shared/Countdown";
import { flagNoticeText, personalApi, trendLabel } from "./personal";

const RING = 2 * Math.PI * 74;  // circumference of the average ring in the header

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
  const activityItems = activity.data?.pages.flatMap((p) => p.items) ?? [];
  const avg: number | null = s?.average_percent ?? null;

  return (
    <div className="dash space-y-6">
      <header className="hero flex flex-wrap items-center justify-between gap-6 px-6 py-6 sm:px-8 sm:py-7">
        <span aria-hidden className="hero-aurora" />
        <span aria-hidden className="hero-light" />
        <span aria-hidden className="hero-sweep" />
        <div className="min-w-0 max-w-xl">
          <span className="hero-pill">
            <i aria-hidden className={cn("live-dot", !todos.length && "opacity-40 [animation:none]")} />
            {loadingTodos ? "Checking what is waiting for you…" : todos.length ? `${todos.length} thing${todos.length === 1 ? "" : "s"} to do` : "You're all caught up"}
          </span>
          <p className="hero-eyebrow mt-3 text-[12px] font-semibold">My dashboard</p>
          <h1 className="mt-0.5 leading-tight text-white">{greeting()}, {me?.user.full_name?.split(" ")[0] ?? ""}</h1>
          <div className="mt-3 flex flex-wrap gap-1.5">
            {(me?.department || me?.designation) && <MetaChip icon={<GraduationCap />}>{[me?.designation, me?.department].filter(Boolean).join(" · ")}</MetaChip>}
            <MetaChip icon={<CalendarClock />}>{s?.pending_assessments ?? 0} pending {s?.pending_assessments === 1 ? "exam" : "exams"}</MetaChip>
            <MetaChip icon={<CheckCircle2 />}>{s?.total_assessments ?? 0} completed</MetaChip>
            {nextExam && <MetaChip icon={<PlayCircle />}>Next: {nextExam.name}</MetaChip>}
          </div>
          <div className="mt-4 flex flex-wrap gap-2">
            <Link to="/my/exams" className="hero-btn hero-btn-primary"><ClipboardCheck className="h-4 w-4" /> My examinations</Link>
            <Link to="/my/progress/results" className="hero-btn hero-btn-ghost"><Award className="h-4 w-4" /> My results</Link>
          </div>
        </div>
        <div className="flex flex-col items-center">
          <div className="hero-ring">
            <svg viewBox="0 0 168 168" aria-hidden>
              <defs><linearGradient id="hero-ring-g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#9db4fa" /><stop offset="1" stopColor="#5eead4" /></linearGradient></defs>
              <circle className="track" cx="84" cy="84" r="74" />
              {avg != null && <circle key={avg} className="value" cx="84" cy="84" r="74"
                style={{ ["--C" as any]: RING, strokeDasharray: `${(Math.max(0, Math.min(100, avg)) / 100) * RING} ${RING}` }} />}
            </svg>
            <div className="figure text-[40px] leading-none text-white">
              {avg == null ? "—" : <CountUp value={avg} decimals={Number.isInteger(avg) ? 0 : 1} suffix="%" />}
            </div>
          </div>
          <p className="mt-2 text-[13px] text-white/70">{avg == null ? "No results yet" : "My average score"}</p>
        </div>
      </header>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="font-display text-base font-semibold text-slate-900">My performance</h2>
        <RangeChips value={range.kind} onChange={range.setKind} start={range.start} end={range.end} onDates={range.setDates}
          kinds={["all", "month", "quarter", "custom"]} />
      </div>

      {summary.error ? <ErrorBox error={summary.error} onRetry={() => summary.refetch()} /> : (
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <KpiTile loading={summary.isLoading} tone="teal" icon={<CheckCircle2 />} label="Completed exams" value={s?.total_assessments ?? 0} href="/my/progress/results"
            hint={s && s.total_assessments ? `${s.passed} passed` : undefined} />
          <KpiTile loading={summary.isLoading} tone="amber" icon={<CalendarClock />} label="Pending exams" value={s?.pending_assessments ?? 0} href="/my/exams" />
          <KpiTile loading={summary.isLoading} tone="indigo" icon={<Target />} label="Passed" value={s?.passed ?? 0}
            delta={marks.data?.change ?? null} deltaLabel=" pts" hint={s && s.total_assessments ? `of ${s.total_assessments} completed` : undefined} />
          <KpiTile loading={summary.isLoading} tone="violet" icon={<Award />} label="Best result" value={pct(s?.highest_percent)} />
        </div>
      )}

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

        <NextExamCard exam={nextExam} serverNow={serverNow} loading={assess.isLoading} />
      </div>

      <MyProgress />

      <div className="grid grid-cols-1 gap-5 xl:grid-cols-3">
        <ChartCard className="xl:col-span-2" title="My marks over time" loading={marks.isLoading} empty={!points.length}
          subtitle={points.length ? `${points.length} result${points.length === 1 ? "" : "s"} · ${trendLabel(marks.data?.change)}` : undefined}
          emptyText="Your marks appear here once a result is released to you."
          csv={{ name: "my-marks", rows: points.map((p) => ({ assessment: p.assessment, date: p.at, marks: p.score, max: p.max_score, percent: p.percent, pass_mark: p.pass_percent, passed: p.passed })) }}>
          {marks.error ? <ErrorBox error={marks.error} /> : <MarksChart points={points} average={marks.data?.average} onPointClick={(p) => nav(`/my/results/${p.attempt_id}`)} />}
        </ChartCard>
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

