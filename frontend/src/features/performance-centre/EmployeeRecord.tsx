/** One employee's complete examination record (TALVO brief §19.3, §19.7): summary, weekly and monthly charts, history. */
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { toast } from "sonner";
import { BookOpen, ClipboardList, Download } from "lucide-react";
import { GradientBars, HorizontalBars, TrendArea } from "@/components/charts";
import { Badge, Button, Card, CardHeader, DataPagination, EmptyState, ErrorBox, PageHeader, SkeletonCard, StatCard, StatGrid, Table, TableEmpty, TableLoading, TBody, Td, Th, THead } from "@/components/ui";
import { download, get, qs } from "@/services/api-client";
import { PersonAvatar } from "@/features/employees/PersonAvatar";
import { Change, Score, TrendBadge } from "./PerformanceCentre";
import { duration, HISTORY_STATUS, pct, statusOf, when, type EmployeeOut } from "./centre";

const PAGE = 25;

export default function EmployeeRecord() {
  const { id } = useParams();
  const [page, setPage] = useState(1);
  const [exporting, setExporting] = useState(false);
  const path = `/performance-centre/employees/${id}`;
  const q = useQuery({ queryKey: ["performance-centre", "employee", id, page], queryFn: () => get<EmployeeOut>(`${path}${qs({ page, page_size: PAGE })}`),
    // Keep the last page while paging, never another employee's record.
    placeholderData: (prev, prevQuery) => (prevQuery?.queryKey[2] === id ? prev : undefined) });
  const d = q.data;
  const crumbs = [{ label: "Results & Performance", to: "/admin/results" }, { label: "Employees", to: "/admin/results/employees" }, { label: d?.employee.name ?? "Employee" }];

  if (q.error) return <div><PageHeader title="Employee record" breadcrumbs={crumbs} /><ErrorBox error={q.error} onRetry={() => q.refetch()} /></div>;
  const s = d?.summary;
  const st = statusOf(s?.status ?? "no_exams");
  const weekly = (d?.weekly ?? []).filter((w) => w.average != null);
  const monthly = (d?.monthly ?? []).filter((m) => m.average != null);
  const exportCsv = async () => {
    setExporting(true);
    try { await download(`${path}?format=csv`, `talvo-examination-history-${id}.csv`); }
    catch (e) { toast.error((e as Error).message); }
    finally { setExporting(false); }
  };

  return (
    <div>
      <PageHeader title={d?.employee.name ?? "Employee record"} breadcrumbs={crumbs}
        description={d ? [d.employee.employee_code ?? `ID ${d.employee.id}`, d.employee.designation, d.employee.department, d.employee.email].filter(Boolean).join(" · ") : undefined}
        actions={<>
          {d && <Button variant="secondary" asChild><Link to={`/admin/employees/${d.employee.id}`}>Open profile</Link></Button>}
          <Button variant="secondary" onClick={exportCsv} loading={exporting}><Download className="h-4 w-4" />Export history</Button>
        </>} />

      {d && (
        <Card className="mb-4 flex flex-wrap items-center gap-4 p-4 animate-rise">
          <PersonAvatar name={d.employee.name} seed={d.employee.id} size="lg" />
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-base font-semibold text-slate-900">{d.employee.name}</span>
              <Badge tone={st.tone}>{st.label}</Badge>
              {d.employee.status !== "active" && <Badge tone="slate">Account {d.employee.status}</Badge>}
              <TrendBadge t={s!.trend} />
            </div>
            <p className="mt-0.5 text-sm text-slate-500">{d.employee.department ?? "No department"}{d.employee.joining_date ? ` · joined ${when(d.employee.joining_date, false)}` : ""}</p>
          </div>
          <dl className="flex gap-6 text-right">
            {([["This week", s!.this_week], ["Last week", s!.last_week], ["This month", s!.month]] as const).map(([k, v]) => (
              <div key={k}><dt className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">{k}</dt><dd className="text-lg font-semibold tabular-nums text-slate-900">{pct(v)}</dd></div>
            ))}
            <div><dt className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">Week on week</dt>
              <dd className="text-lg"><Change v={s!.this_week != null && s!.last_week != null ? s!.this_week - s!.last_week : null} /></dd></div>
          </dl>
        </Card>
      )}

      <StatGrid className="mb-4">
        <StatCard loading={q.isLoading} label="Total exams" value={s?.total ?? 0} />
        <StatCard loading={q.isLoading} label="Completed" value={s?.completed ?? 0} tone="good" />
        <StatCard loading={q.isLoading} label="Pending" value={(s?.pending ?? 0) + (s?.in_progress ?? 0)} tone={s && s.pending + s.in_progress ? "warn" : "default"} />
        <StatCard loading={q.isLoading} label="Missed" value={s?.missed ?? 0} tone={s?.missed ? "bad" : "default"} />
        <StatCard loading={q.isLoading} label="Average score" value={s?.average == null ? "—" : pct(s.average)} hint={`from ${s?.evaluated ?? 0} evaluated`} />
        <StatCard loading={q.isLoading} label="Highest" value={s?.highest == null ? "—" : pct(s.highest)} />
        <StatCard loading={q.isLoading} label="Lowest" value={s?.lowest == null ? "—" : pct(s.lowest)} />
      </StatGrid>

      <div className="mb-4 grid gap-4 lg:grid-cols-2">
        {q.isLoading ? <><SkeletonCard chart /><SkeletonCard chart /></> : (
          <>
            <Card>
              <CardHeader title="Weekly performance" description="Average score per week, last 12 weeks. Weeks with no evaluated examination are left out." />
              <div className="p-4 pt-0">
                {weekly.length ? <TrendArea data={weekly} x="label" y="average" label="Weekly average score" unit="%" domain={[0, 100]} format={(v) => pct(v)} />
                  : <EmptyState icon={<ClipboardList />} title="No evaluated examinations in the last 12 weeks" />}
              </div>
            </Card>
            <Card>
              <CardHeader title="Monthly performance" description="Average score per month, last 12 months." />
              <div className="p-4 pt-0">
                {monthly.length ? <GradientBars data={monthly} x="label" y="average" label="Monthly average score" unit="%" domain={[0, 100]} format={(v, row) => `${pct(v)} · ${row?.count ?? 0} exam${row?.count === 1 ? "" : "s"}`} />
                  : <EmptyState icon={<ClipboardList />} title="No evaluated examinations in the last 12 months" />}
              </div>
            </Card>
          </>
        )}
      </div>

      {!!d?.modules.length && (
        <Card className="mb-4">
          <CardHeader title="Module-wise performance" description="Average score of evaluated examinations drawn from each module." icon={<BookOpen className="h-4 w-4" />} />
          <div className="p-4 pt-0">
            <HorizontalBars items={d.modules.filter((m) => m.average != null).map((m) => ({ label: m.module, value: m.average!, hint: `${m.count} exam${m.count === 1 ? "" : "s"}` }))}
              format={(v) => pct(v)} max={100} ranked={false} />
          </div>
        </Card>
      )}

      <Card className="overflow-hidden">
        <CardHeader title="Complete examination history" description="Every examination assigned to this employee, newest first." />
        <Table sticky>
          <THead>
            <Th className="min-w-[14rem]">Examination</Th><Th>Module</Th><Th>Assigned</Th><Th>Scheduled</Th><Th>Attempted</Th><Th>Status</Th>
            <Th className="text-right">Marks</Th><Th>Percentage</Th><Th className="text-right">Time taken</Th><Th>Result</Th><Th><span className="sr-only">Open</span></Th>
          </THead>
          <TBody>
            {q.isLoading ? <TableLoading cols={11} rows={6} /> : !d?.history.items.length ? (
              <TableEmpty colSpan={11} icon={<ClipboardList />} title="No examinations assigned yet" description="Examinations appear here as soon as this employee is assigned one." />
            ) : d.history.items.map((h) => {
              const hs = HISTORY_STATUS[h.status];
              return (
                <tr key={h.assignment_id}>
                  <Td><Link to={`/admin/instances/${h.instance_id}`} className="font-medium text-slate-900 hover:text-accent-700 hover:underline">{h.examination}</Link></Td>
                  <Td className="text-slate-600">{h.modules.join(", ") || "—"}</Td>
                  <Td className="whitespace-nowrap text-slate-600">{when(h.assigned_at, false)}</Td>
                  <Td className="whitespace-nowrap text-slate-600">{when(h.scheduled_at)}</Td>
                  <Td className="whitespace-nowrap text-slate-600">{when(h.attempted_at)}</Td>
                  <Td><Badge tone={hs.tone}>{hs.label}</Badge></Td>
                  <Td className="text-right tabular-nums">{h.evaluated ? `${h.marks} / ${h.total_marks}` : "—"}</Td>
                  <Td>{h.evaluated ? <Score v={h.percentage} bar /> : <span className="text-xs text-slate-400">{h.status === "completed" ? "Being evaluated" : "Not counted"}</span>}</Td>
                  <Td className="whitespace-nowrap text-right tabular-nums text-slate-600">{duration(h.duration_seconds)}</Td>
                  <Td>{h.result ? <Badge tone={h.result === "pass" ? "green" : "red"}>{h.result === "pass" ? "Pass" : "Fail"}</Badge> : <span className="text-slate-400">—</span>}</Td>
                  <Td>{h.attempt_id && h.evaluated ? <Link to={`/admin/attempts/${h.attempt_id}`} className="whitespace-nowrap text-sm font-medium text-accent-700 hover:underline">View result<span className="sr-only"> of {h.examination}</span></Link> : null}</Td>
                </tr>
              );
            })}
          </TBody>
        </Table>
        <DataPagination page={page} pageSize={PAGE} total={d?.history.total ?? 0} onPage={setPage} noun="examinations" />
      </Card>
    </div>
  );
}
