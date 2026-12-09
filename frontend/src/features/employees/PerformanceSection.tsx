/** An employee's performance for admins and managers (design 2026-12-07): every evaluated result, released or not,
 *  skills, months, modules, activity, published feedback and — only with integrity rights — flagged events.
 *  Data: GET /employees/{id}/performance. */
import { useQuery } from "@tanstack/react-query";
import { Award, BookOpen, CheckCircle2, ClipboardCheck, MessageSquare, ShieldAlert, Target, XCircle } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";
import { ChartCard, DonutCard, KpiTile, MarksChart, SkillBars } from "@/components/dashboard";
import { Badge, Card, CardHeader, EmptyState, ErrorBox, Table, TBody, Td, Th, THead } from "@/components/ui";
import { get } from "@/services/api-client";
import { fmtDate, fmtDateTime } from "@/utils";
import { monthLabel } from "@/components/shared/performance";
import { severityMeta, stageLabel, stageTone } from "@/features/security/helpers";
import { trendLabel, type ActivityItem, type Marks, type MonthRow, type SkillTrend, type Summary } from "@/features/dashboard/personal";

type Profile = {
  user: { id: number; name: string; email: string };
  summary: Summary; marks: Marks; skills: SkillTrend[]; monthly: MonthRow[];
  modules: { module_id: number; name: string; status: string; percent: number; passed: boolean }[];
  activity: ActivityItem[];
  flags: { id: number; label: string; assessment: string | null; at: string; severity: string; stage: string; outcome: string | null }[] | null;
  feedback: { at: string; by: string | null; text: string; source: string; review_id: number }[];
};

const pct = (v: number | null | undefined) => (v == null ? "—" : `${Math.round(v * 10) / 10}%`);

export function PerformanceSection({ uid }: { uid: number }) {
  const nav = useNavigate();
  const q = useQuery({ queryKey: ["employee-performance", uid], queryFn: () => get<Profile>(`/employees/${uid}/performance`) });
  if (q.error) return <ErrorBox error={q.error} onRetry={() => q.refetch()} />;
  const p = q.data;
  const s = p?.summary;
  const loading = q.isLoading;
  const months = (p?.monthly ?? []).filter((m) => m.completed);
  const last = months[months.length - 1], prev = months[months.length - 2];
  const modules = p?.modules ?? [];

  return (
    <div className="space-y-5">
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-6">
        <KpiTile loading={loading} tone="indigo" icon={<Target />} label="Average marks" value={pct(s?.average_percent)} delta={p?.marks.change ?? null} deltaLabel=" pts" />
        <KpiTile loading={loading} tone="violet" icon={<Award />} label="Best result" value={pct(s?.highest_percent)} />
        <KpiTile loading={loading} tone="indigo" icon={<ClipboardCheck />} label="Assessments" value={s?.total_assessments ?? 0} />
        <KpiTile loading={loading} tone="teal" icon={<CheckCircle2 />} label="Passed" value={s?.passed ?? 0} />
        <KpiTile loading={loading} tone="red" icon={<XCircle />} label="Not passed" value={s?.failed ?? 0} />
        <KpiTile loading={loading} tone="teal" icon={<BookOpen />} label="Modules completed" value={s ? `${s.completed_modules}/${s.total_modules}` : "—"}
          hint={s?.pending_assessments ? `${s.pending_assessments} assessment${s.pending_assessments === 1 ? "" : "s"} pending` : undefined} />
      </div>

      <div className="grid grid-cols-1 gap-5 xl:grid-cols-3">
        <ChartCard className="xl:col-span-2" title="Marks over time" loading={loading} empty={!p?.marks.points.length}
          subtitle={p?.marks.points.length ? `All evaluated results, released or not · ${trendLabel(p.marks.change)}` : undefined}
          emptyText="No evaluated results yet."
          csv={{ name: `marks-${uid}`, rows: (p?.marks.points ?? []).map((x) => ({ assessment: x.assessment, date: x.at, marks: x.score, max: x.max_score, percent: x.percent, pass_mark: x.pass_percent, passed: x.passed })) }}>
          {p && <MarksChart points={p.marks.points} average={p.marks.average} onPointClick={(x) => nav(`/admin/attempts/${x.attempt_id}`)} />}
        </ChartCard>
        <ChartCard title="Skills" subtitle="Latest result and change since the first" loading={loading} empty={!p?.skills.length}
          csv={{ name: `skills-${uid}`, rows: (p?.skills ?? []).map((x) => ({ skill: x.skill, first: x.first, latest: x.latest, change: x.change })) }}>
          <SkillBars items={(p?.skills ?? []).map((x) => ({ id: x.skill_id, name: x.skill, percent: x.latest, change: x.attempts > 1 ? x.change : null }))} />
        </ChartCard>
      </div>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-3">
        <Card>
          <CardHeader title="Month on month" description="Completed and passed assessments" />
          {loading ? null : !months.length ? <EmptyState title="No results in the last 6 months" /> : (
            <div className="space-y-3 p-5 text-sm">
              {last && <MonthLine label={monthLabel(last.month)} m={last} />}
              {prev && <MonthLine label={monthLabel(prev.month)} m={prev} />}
              {last && prev && last.pass_rate != null && prev.pass_rate != null && (
                <p className="text-xs text-slate-500">Pass rate {last.pass_rate >= prev.pass_rate ? "up" : "down"} {Math.abs(Math.round((last.pass_rate - prev.pass_rate) * 10) / 10)} points on the month before.</p>
              )}
            </div>
          )}
        </Card>
        <DonutCard title="Modules" loading={loading} centerLabel="modules" data={[
          { label: "Completed", value: modules.filter((m) => m.status === "completed").length },
          { label: "In progress", value: modules.filter((m) => m.status === "in_progress").length },
          { label: "Not started", value: modules.filter((m) => !["completed", "in_progress"].includes(m.status)).length },
        ]} csvName={`modules-${uid}`} emptyText="No modules assigned." />
        <Card className="flex flex-col">
          <CardHeader title="Recent activity" />
          {!p?.activity.length ? <EmptyState title="No activity yet" /> : (
            <ol className="space-y-0.5 px-3 py-2">
              {p.activity.slice(0, 8).map((a) => (
                <li key={a.id} className="flex items-start gap-3 rounded-lg px-2 py-1.5">
                  <span aria-hidden className="mt-1.5 h-2 w-2 shrink-0 rounded-full" style={{ background: "var(--accent-indigo)" }} />
                  <span className="min-w-0 flex-1">
                    {a.link ? <Link to={a.link} className="block text-[13px] text-slate-800 hover:underline">{a.title}</Link> : <span className="block text-[13px] text-slate-800">{a.title}</span>}
                    <span className="block text-[11px] text-slate-500">{fmtDateTime(a.at)}</span>
                  </span>
                </li>
              ))}
            </ol>
          )}
        </Card>
      </div>

      {p?.flags && (
        <Card>
          <CardHeader icon={<ShieldAlert />} title="Flagged activity" description="Events recorded by exam monitoring. Each one is for human review; a recorded event is not a finding." />
          {!p.flags.length ? <EmptyState title="No flagged events" /> : (
            <Table>
              <THead><Th>Event</Th><Th>Assessment</Th><Th>Date</Th><Th>Severity</Th><Th>Stage</Th><Th>Outcome</Th></THead>
              <TBody>
                {p.flags.map((x) => (
                  <tr key={x.id} className="hover:bg-slate-50">
                    <Td><Link className="font-medium text-accent-700 hover:underline" to={`/admin/security/incidents/${x.id}`}>{x.label}</Link></Td>
                    <Td>{x.assessment ?? "—"}</Td>
                    <Td className="whitespace-nowrap">{fmtDateTime(x.at)}</Td>
                    <Td><span className={`inline-flex rounded-full px-2 py-0.5 text-[11px] font-semibold ring-1 ring-inset ${severityMeta(x.severity).cls}`}>{severityMeta(x.severity).label}</span></Td>
                    <Td><Badge tone={stageTone(x.stage)}>{stageLabel(x.stage)}</Badge></Td>
                    <Td>{x.outcome ?? "—"}</Td>
                  </tr>
                ))}
              </TBody>
            </Table>
          )}
        </Card>
      )}

      <Card>
        <CardHeader icon={<MessageSquare />} title="Feedback" description="Published monthly reviews" />
        {!p?.feedback.length ? <EmptyState title="No published feedback yet" /> : (
          <ul className="divide-y divide-slate-100">
            {p.feedback.map((f) => (
              <li key={f.review_id} className="px-5 py-3 text-sm">
                <Link to={`/admin/performance/reviews/${f.review_id}`} className="text-slate-800 hover:underline">{f.text}</Link>
                <div className="mt-0.5 text-xs text-slate-500">{fmtDate(f.at)}{f.by ? ` · ${f.by}` : ""}</div>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}

function MonthLine({ label, m }: { label: string; m: MonthRow }) {
  return (
    <div className="flex items-center justify-between gap-3">
      <span className="text-slate-700">{label}</span>
      <span className="tabular-nums text-slate-900"><b>{m.passed}</b>/{m.completed} passed{m.pass_rate != null ? ` · ${m.pass_rate}%` : ""}</span>
    </div>
  );
}
