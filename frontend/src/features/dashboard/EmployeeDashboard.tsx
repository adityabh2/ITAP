/**
 * My Home: what to do now first, then how things are going. Four figures, open and upcoming examinations beside the
 * latest results, monthly score beside skill results, notifications beside recent activity. Only results already
 * released to the person are used, and nothing here is about anybody else.
 */
import { useQuery } from "@tanstack/react-query";
import { Award, Bell, BookOpen, CalendarClock, CheckCircle2, Circle, ClipboardCheck, GraduationCap, Info, ListTodo, PlayCircle, Sparkles, Target } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { TrendArea } from "@/components/charts";
import { ChartCard, Hero3D, KpiTile, SkillBars } from "@/components/dashboard";
import { SkillChips, useKnownSkills } from "@/features/skills/SkillSources";
import { Badge, Button, Card, CardHeader, EmptyState, ErrorBox, SkeletonText } from "@/components/ui";
import { Countdown } from "@/components/shared/Countdown";
import { useAuth } from "@/contexts/AuthContext";
import { get } from "@/services/api-client";
import { cn, fmtDate, fmtDateTime } from "@/utils";
import type { Topic } from "@/features/expertise/topics";
import { flagNoticeText, personalApi, profileSteps } from "./personal";

type Progress = { summary: { average: number | null; evaluated: number }; monthly: { start: string; label: string; average: number | null; count: number }[] };
type Note = { id: number; title: string; body?: string | null; link?: string | null; at: string; read_at?: string | null };

function greeting() {
  const h = new Date().getHours();
  return h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
}
const pct = (v: number | null | undefined) => (v == null ? "—" : `${Math.round(v * 10) / 10}%`);
const linkCls = "text-xs font-semibold text-accent-700 hover:underline";

type Todo = { key: string; sort: number; icon: ReactNode; title: string; detail: ReactNode; action: ReactNode; urgent?: boolean };

export default function MyDashboard() {
  const { me } = useAuth();
  const summary = useQuery({ queryKey: ["my-perf-summary"], queryFn: personalApi.summary });
  const marks = useQuery({ queryKey: ["my-perf-marks", {}], queryFn: () => personalApi.marks({}) });
  const flags = useQuery({ queryKey: ["my-flags"], queryFn: personalApi.flags });
  const assess = useQuery({ queryKey: ["my-assessments"], queryFn: () => get<any>("/my/assessments") });
  const learning = useQuery({ queryKey: ["my-learning"], queryFn: () => get<any>("/my/learning") });
  const plans = useQuery({ queryKey: ["my-development"], queryFn: () => get<any[]>("/my/development") });
  const skills = useQuery({ queryKey: ["my-perf-skills", {}], queryFn: () => personalApi.skills({}) });
  const progress = useQuery({ queryKey: ["my-progress"], queryFn: () => get<Progress>("/dashboard/me/progress") });
  const activity = useQuery({ queryKey: ["my-activity", 5], queryFn: () => personalApi.activity(1, 5) });
  const notes = useQuery({ queryKey: ["notifications", "home"], queryFn: () => get<{ unread: number; items: Note[] }>("/notifications?limit=5") });

  const topics = useQuery({ queryKey: ["my-expertise"], queryFn: () => get<{ topics: Topic[] }>("/me/expertise") });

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
  const results = [...(marks.data?.points ?? [])].reverse().slice(0, 5);
  const monthly = (progress.data?.monthly ?? []).filter((m) => m.average != null);
  const bars = [...(skills.data ?? [])].sort((a, b) => b.attempts - a.attempts).slice(0, 7);
  const known = useKnownSkills(!skills.isLoading && !bars.length);
  const steps = profileSteps(me, topics.data?.topics ?? []), missing = steps.filter((x) => !x.done), next = missing.find((x) => x.to);
  const role = [me?.designation, me?.department].filter(Boolean).join(", ");

  return (
    <div className="space-y-5">
      <Hero3D title={`${greeting()}, ${me?.user.full_name?.split(" ")[0] ?? ""}`}
        text={loadingTodos ? role : `${role ? `${role}. ` : ""}${todos.length ? `${todos.length} thing${todos.length === 1 ? "" : "s"} to do.` : "You are all caught up."}`}
        ring={missing.length ? { value: Math.round(((steps.length - missing.length) / steps.length) * 100), label: "of your profile is done" } : { value: s?.average_percent, label: "average score" }}
        facts={s ? [{ label: "examinations to take", value: s.pending_assessments, to: "/my/exams" }, { label: "completed", value: s.total_assessments, to: "/my/progress/results" }] : []}
        actions={topics.isSuccess && next?.to ? <Button asChild><Link to={next.to}>{next.action}</Link></Button> : todos[0]?.urgent ? todos[0].action : undefined} />

      {topics.isSuccess && missing.length > 0 && <Card className="flex flex-wrap items-center gap-x-8 gap-y-3 px-5 py-4">
        <h2 className="text-sm font-semibold text-slate-900">Complete your profile</h2>
        <ul className="flex flex-1 flex-wrap gap-x-6 gap-y-2 text-sm">{steps.map((x) => <li key={x.label} className="flex items-center gap-2">
          {x.done ? <CheckCircle2 aria-label="Done" className="h-4 w-4 text-emerald-600" /> : <Circle aria-label="Missing" className="h-4 w-4 text-slate-400" />}
          {x.done ? <span className="text-slate-500">{x.label}</span> : x.to ? <Link to={x.to} className="font-medium text-accent-700 hover:underline">{x.label}</Link> : <span className="text-slate-700">{x.label} (HR sets it)</span>}</li>)}</ul>
      </Card>}

      {summary.error ? <ErrorBox error={summary.error} onRetry={() => summary.refetch()} /> : (
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <KpiTile loading={summary.isLoading} tone="indigo" icon={<CalendarClock />} label="Pending examinations" value={s?.pending_assessments ?? 0} href="/my/exams" />
          <KpiTile loading={summary.isLoading} tone="indigo" icon={<CheckCircle2 />} label="Completed examinations" value={s?.total_assessments ?? 0} href="/my/progress/results"
            hint={s?.total_assessments ? `${s.passed} passed` : undefined} />
          <KpiTile loading={summary.isLoading} tone="indigo" icon={<Target />} label="Average score" value={pct(s?.average_percent)} />
          <KpiTile loading={summary.isLoading} tone="indigo" icon={<Award />} label="Best result" value={pct(s?.highest_percent)} />
        </div>
      )}

      <div className="grid grid-cols-1 gap-5 xl:grid-cols-3">
        <Card className="xl:col-span-2">
          <CardHeader icon={<ListTodo />} title="What to do now" description="Open examinations first, then overdue learning and what is coming up." actions={<Link to="/my/exams" className={linkCls}>All examinations</Link>} />
          {loadingTodos ? <div className="p-5"><SkeletonText lines={5} /></div> : assess.error ? <div className="p-4"><ErrorBox error={assess.error} /></div> : !todos.length ? (
            <EmptyState icon={<CheckCircle2 />} title="Nothing is waiting" description="New examinations and learning appear here as soon as they are assigned to you." />
          ) : (
            <ul className="divide-y divide-slate-100">
              {todos.slice(0, 6).map((t) => (
                <li key={t.key} className="flex flex-wrap items-center gap-3 px-5 py-3.5">
                  <span className={cn("grid h-9 w-9 shrink-0 place-items-center rounded-control [&_svg]:h-4 [&_svg]:w-4", t.urgent ? "bg-accent-600 text-white" : "bg-slate-100 text-slate-600")} aria-hidden>{t.icon}</span>
                  <span className="min-w-[12rem] flex-1">
                    <span className="block text-sm font-medium text-slate-900">{t.title}</span>
                    <span className="block text-xs text-slate-500">{t.detail}</span>
                  </span>
                  {t.action}
                </li>
              ))}
            </ul>
          )}
          {todos.length > 6 && <p className="border-t border-slate-100 px-5 py-2 text-xs text-slate-500">Showing 6 of {todos.length}. See also <Link className="text-accent-700 hover:underline" to="/my/learning">learning modules</Link>.</p>}
        </Card>
        <Card>
          <CardHeader icon={<Award />} title="Latest results" actions={<Link to="/my/progress/results" className={linkCls}>All results</Link>} />
          {marks.isLoading ? <div className="p-5"><SkeletonText lines={4} /></div> : marks.error ? <div className="p-4"><ErrorBox error={marks.error} /></div> : !results.length ? (
            <EmptyState icon={<Award />} title="No results yet" description="Your marks appear here once a result is released to you." />
          ) : (
            <ul className="divide-y divide-slate-100">
              {results.map((r) => (
                <li key={r.attempt_id}><Link to={`/my/results/${r.attempt_id}`} className="flex items-center gap-3 px-5 py-3 text-sm transition-colors hover:bg-slate-50">
                  <span className="min-w-0 flex-1"><span className="block truncate font-medium text-slate-900">{r.assessment}</span><span className="block text-xs text-slate-500">{fmtDate(r.at)} · {r.score} of {r.max_score} marks</span></span>
                  <span className="text-right"><b className="block tabular-nums text-slate-900">{pct(r.percent)}</b>{r.passed != null && <span className={cn("text-xs font-medium", r.passed ? "text-emerald-700" : "text-red-700")}>{r.passed ? "Passed" : "Not passed"}</span>}</span>
                </Link></li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
        <ChartCard title="My average score by month" subtitle="Released results only" loading={progress.isLoading} empty={!monthly.length} emptyText="Appears once a result is released to you." height={220}
          csv={{ name: "my-monthly-score", rows: (progress.data?.monthly ?? []).map((m) => ({ month: m.label, average: m.average, examinations: m.count })) }}>
          <TrendArea data={monthly} x="label" y="average" label="My average score" unit="%" domain={[0, 100]} format={(v) => pct(v)} height={220} />
        </ChartCard>
        <ChartCard title={bars.length || !known.length ? "My skills in examinations" : "My skills"} loading={skills.isLoading} empty={!bars.length && !known.length} height={220}
          subtitle={bars.length || !known.length ? "Latest score on each skill, and the change since the first" : "Not tested yet. Scores appear here after your first examination."}
          emptyText="Appears once an examination that tests your skills is released." actions={<Link to="/my/insights/skills" className={linkCls}>My Skills</Link>}>
          {bars.length ? <SkillBars items={bars.map((x) => ({ id: x.skill_id, name: x.skill, percent: x.latest, change: x.attempts > 1 ? x.change : null }))} /> : <div className="px-1 py-2"><SkillChips items={known} /></div>}
        </ChartCard>
      </div>

      <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
        <Card>
          <CardHeader icon={<Bell />} title="Notifications" actions={<Link to="/notifications" className={linkCls}>{notes.data?.unread ? `${notes.data.unread} unread` : "All notifications"}</Link>} />
          <Lines loading={notes.isLoading} error={notes.error} empty="No notifications yet" rows={(notes.data?.items ?? []).slice(0, 5).map((n) => ({ id: n.id, title: n.title, at: n.at, to: n.link ?? "/notifications", strong: !n.read_at }))} />
        </Card>
        <Card>
          <CardHeader icon={<Sparkles />} title="Recent activity" />
          <Lines loading={activity.isLoading} error={activity.error} empty="No activity yet" rows={(activity.data?.items ?? []).map((a) => ({ id: a.id, title: a.title, at: a.at, to: a.link ?? null }))} />
        </Card>
      </div>

      {(flags.data ?? []).length > 0 && (
        <Card>
          <CardHeader icon={<Info />} title="Examination notices" description="What was recorded during your examinations and where its review stands. A recorded event is not a finding." />
          <ul className="divide-y divide-slate-100">
            {flags.data!.map((n) => (
              <li key={n.attempt_id} className="flex items-start gap-3 px-5 py-3 text-sm">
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

function Lines({ rows, loading, error, empty }: { rows: { id: number | string; title: string; at: string; to: string | null; strong?: boolean }[]; loading: boolean; error: unknown; empty: string }) {
  if (loading) return <div className="p-5"><SkeletonText lines={4} /></div>;
  if (error) return <div className="p-4"><ErrorBox error={error} /></div>;
  if (!rows.length) return <EmptyState title={empty} />;
  return (
    <ul className="divide-y divide-slate-100">
      {rows.map((r) => {
        const body = <><span className={cn("min-w-0 flex-1", r.strong ? "font-medium text-slate-900" : "text-slate-700")}>{r.title}{r.strong && <Badge tone="blue" className="ml-2">New</Badge>}</span>
          <span className="shrink-0 text-xs text-slate-500">{fmtDateTime(r.at)}</span></>;
        const cls = "flex items-start gap-3 px-5 py-3 text-sm";
        return <li key={r.id}>{r.to ? <Link to={r.to} className={cn(cls, "transition-colors hover:bg-slate-50")}>{body}</Link> : <div className={cls}>{body}</div>}</li>;
      })}
    </ul>
  );
}
