import { useQuery } from "@tanstack/react-query";
import { Activity, CalendarClock, CheckCircle2, ClipboardCheck, Download, FileBarChart, Lock, PlayCircle, Users, XCircle } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import {
  Button, Card, CardHeader, EmptyState, ErrorBox, Field, Input, Loading, PageHeader, Select, StatCard, StatGrid, TBody, Td, Th, THead, Table,
} from "@/components/ui";
import { download, get, qs } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { useDepartments, useDesignations, useEmployeeOptions, useSkills } from "@/hooks/useApi";
import { localInputToIso, pct } from "@/utils";
import { SimpleBars } from "@/components/charts/SimpleBars";
import { todayIso } from "@/components/shared/assessment";

const dayStart = (d: string) => (d ? localInputToIso(`${d}T00:00`) : "");
const dayEnd = (d: string) => (d ? localInputToIso(`${d}T23:59`) : "");
const PREVIEW_ROWS = 200;

function AssessmentDashboard() {
  const depts = useDepartments();
  const [start, setStart] = useState(todayIso(-30));
  const [end, setEnd] = useState(todayIso());
  const [dept, setDept] = useState("");
  const params = { start: dayStart(start), end: dayEnd(end), department_id: dept };
  const q = useQuery({ queryKey: ["dashboard-assessments", params], queryFn: () => get<any>(`/dashboard/assessments${qs(params)}`) });
  const d = q.data;
  const evaluated = d ? d.passed + d.failed : 0;

  return (
    <section className="mb-8">
      <Card className="mb-4 flex flex-wrap items-end gap-3 px-4 py-3">
        <div className="mr-auto self-center">
          <h2 className="text-sm font-semibold text-slate-900">Assessment dashboard</h2>
          <p className="mt-0.5 text-xs text-slate-500">Sessions, attempts and outcomes for the chosen period</p>
        </div>
        <Field label="From"><Input type="date" value={start} onChange={(e) => setStart(e.target.value)} /></Field>
        <Field label="To"><Input type="date" value={end} onChange={(e) => setEnd(e.target.value)} /></Field>
        <Field label="Department">
          <Select value={dept} onChange={(e) => setDept(e.target.value)}>
            <option value="">All departments</option>
            {(depts.data ?? []).map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
          </Select>
        </Field>
      </Card>
      {q.isLoading ? <Loading /> : q.error ? <ErrorBox error={q.error} /> : (
        <>
          <StatGrid className="mb-4 md:grid-cols-3 xl:grid-cols-6">
            <StatCard icon={<CalendarClock />} label="Scheduled sessions" value={d.scheduled} hint="Not yet open" />
            <StatCard icon={<PlayCircle />} label="Open now" value={d.open_now} />
            <StatCard icon={<Activity />} label="Active attempts" value={d.active_attempts} />
            <StatCard icon={<Users />} label="Participation" value={pct(d.participation_pct)} hint={`${d.completed} completed · ${d.missed} missed`} />
            <StatCard icon={<CheckCircle2 />} label="Passed" value={d.passed} tone="good" hint={evaluated ? `${pct((d.passed / evaluated) * 100)} pass rate` : undefined} />
            <StatCard icon={<XCircle />} label="Failed" value={d.failed} tone={d.failed ? "bad" : "default"} />
          </StatGrid>
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
            <Card className="lg:col-span-2">
              <CardHeader title="Score distribution" description="Evaluated attempts submitted in the period, by percentage band." />
              {!evaluated ? <EmptyState icon={<ClipboardCheck />} title="No evaluated attempts" description="Nothing was submitted and evaluated in this period." /> : (
                <div className="p-4"><SimpleBars data={d.score_distribution} x="range" y="count" label="Attempts" /></div>
              )}
            </Card>
            <Card>
              <CardHeader title="How attempts ended" description="Automatic submissions are made by the server clock." />
              <div className="space-y-3 p-5 text-sm">
                <Row label="Submitted by candidate" value={Math.max(0, evaluated - d.auto_submissions - d.violation_submissions)} />
                <Row label="Auto-submitted (time expired / window closed)" value={d.auto_submissions} />
                <Row label="Auto-submitted by violation policy" value={d.violation_submissions} bad />
              </div>
            </Card>
          </div>
        </>
      )}
    </section>
  );
}

function Row({ label, value, bad }: { label: string; value: number; bad?: boolean }) {
  return (
    <div className="flex items-center justify-between border-b border-slate-100 pb-2 last:border-0">
      <span className="text-slate-600">{label}</span>
      <span className={bad && value ? "font-semibold tabular-nums text-red-700" : "font-semibold tabular-nums text-slate-900"}>{value}</span>
    </div>
  );
}

type ReportDef = { key: string; title: string; filters?: string[] };
const EMPTY = { kind: "", department_id: "", designation_id: "", user_id: "", start: "", end: "", month: "", skill_id: "", module_id: "", assessment_id: "" };

function ReportRunner() {
  const reports = useQuery({ queryKey: ["reports"], queryFn: () => get<ReportDef[]>("/reports") });
  const depts = useDepartments();
  const skills = useSkills();
  const modules = useQuery({ queryKey: ["report-modules"], retry: false, queryFn: () => get<any>("/modules"), staleTime: 60_000 });
  const assessments = useQuery({ queryKey: ["report-assessments"], retry: false, queryFn: () => get<any[]>("/assessments"), staleTime: 60_000 });
  const moduleList: any[] = Array.isArray(modules.data) ? modules.data : modules.data?.items ?? [];
  const [f, setF] = useState(EMPTY);
  const desigs = useDesignations(f.department_id ? Number(f.department_id) : null);
  const emps = useEmployeeOptions();
  const [ran, setRan] = useState<typeof f | null>(null);
  const [busyFmt, setBusyFmt] = useState<string | null>(null);
  const set = (k: keyof typeof f, v: string) => setF((p) => ({ ...p, [k]: v }));
  const def = reports.data?.find((r) => r.key === f.kind);
  const allowed = (k: string) => !def?.filters || def.filters.includes(k);
  const params = (x: typeof f) => {
    const d = reports.data?.find((r) => r.key === x.kind);
    const ok = (k: string) => !d?.filters || d.filters.includes(k);
    const all: Record<string, string> = {
      department_id: x.department_id, designation_id: x.designation_id, user_id: x.user_id, start: dayStart(x.start),
      end: dayEnd(x.end), month: x.month, skill_id: x.skill_id, module_id: x.module_id, assessment_id: x.assessment_id,
    };
    return Object.fromEntries(Object.entries(all).filter(([k]) => ok(k)));
  };
  const preview = useQuery({
    queryKey: ["report", ran], enabled: !!ran?.kind,
    queryFn: () => get<{ title: string; columns: string[]; rows: any[][]; total?: number }>(`/reports/${ran!.kind}${qs({ format: "json", ...params(ran!) })}`),
  });
  const rangeErr = f.start && f.end && f.end < f.start ? "End date is before start date" : "";

  async function exportAs(format: "csv" | "xlsx" | "pdf") {
    if (!f.kind || rangeErr) return;
    setBusyFmt(format);
    try {
      await download(`/reports/${f.kind}${qs({ format, ...params(f) })}`, `talvo-${f.kind}.${format}`);
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusyFmt(null);
    }
  }

  return (
    <Card>
      <CardHeader title="Reports" description="Choose a report and filters, preview it, then export. All figures are limited to employees within your authorised scope." />
      <div className="space-y-4 border-b border-slate-100 p-5">
        {reports.error && <ErrorBox error={reports.error} />}
        <div className="grid grid-cols-1 gap-3 md:grid-cols-4">
          <Field label="Report" className="md:col-span-2">
            <Select value={f.kind} onChange={(e) => set("kind", e.target.value)}>
              <option value="">Choose a report…</option>
              {(reports.data ?? []).map((r) => <option key={r.key} value={r.key}>{r.title}</option>)}
            </Select>
          </Field>
          {allowed("month") ? (
            <Field label="Month" hint="For monthly reports (ratings, monthly performance, work).">
              <Input type="month" value={f.month} onChange={(e) => set("month", e.target.value)} />
            </Field>
          ) : <div />}
          <div />
          {allowed("department_id") && <Field label="Department">
            <Select value={f.department_id} onChange={(e) => setF((p) => ({ ...p, department_id: e.target.value, designation_id: "" }))}>
              <option value="">All</option>{(depts.data ?? []).map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
            </Select>
          </Field>}
          {allowed("designation_id") && <Field label="Designation">
            <Select value={f.designation_id} onChange={(e) => set("designation_id", e.target.value)}>
              <option value="">All</option>{(desigs.data ?? []).map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
            </Select>
          </Field>}
          {allowed("user_id") && <Field label="Employee">
            <Select value={f.user_id} onChange={(e) => set("user_id", e.target.value)}>
              <option value="">All</option>{(emps.data ?? []).map((x) => <option key={x.id} value={x.id}>{x.full_name}</option>)}
            </Select>
          </Field>}
          {allowed("start") && <div className="grid grid-cols-2 gap-2">
            <Field label="From"><Input type="date" value={f.start} onChange={(e) => set("start", e.target.value)} /></Field>
            <Field label="To" error={rangeErr}><Input type="date" value={f.end} onChange={(e) => set("end", e.target.value)} /></Field>
          </div>}
          {allowed("skill_id") && <Field label="Skill">
            <Select value={f.skill_id} onChange={(e) => set("skill_id", e.target.value)}>
              <option value="">All</option>{(skills.data ?? []).map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
            </Select>
          </Field>}
          {allowed("module_id") && <Field label="Module">
            <Select value={f.module_id} onChange={(e) => set("module_id", e.target.value)}>
              <option value="">All</option>{moduleList.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
            </Select>
          </Field>}
          {allowed("assessment_id") && <Field label="Assessment">
            <Select value={f.assessment_id} onChange={(e) => set("assessment_id", e.target.value)}>
              <option value="">All</option>{(assessments.data ?? []).map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
            </Select>
          </Field>}
        </div>
        <p className="text-xs text-slate-500">
          Only the filters a report supports are shown. If no date range is given, date-based reports cover the last 30 days.
          Large CSV exports are streamed; PDF exports include at most 5,000 rows — use CSV or Excel for more.
        </p>
        <div className="flex flex-wrap gap-2">
          <Button disabled={!f.kind || !!rangeErr} onClick={() => setRan({ ...f })}>Preview</Button>
          {(["csv", "xlsx", "pdf"] as const).map((fmt) => (
            <Button key={fmt} variant="secondary" disabled={!f.kind || !!rangeErr} loading={busyFmt === fmt} onClick={() => exportAs(fmt)}>
              <Download className="h-4 w-4" /> {fmt === "xlsx" ? "Excel" : fmt.toUpperCase()}
            </Button>
          ))}
        </div>
      </div>
      {!ran ? (
        <EmptyState icon={<FileBarChart />} title="No report previewed" description="Pick a report and select Preview to see the data here." />
      ) : preview.isLoading ? <Loading /> : preview.error ? <div className="p-4"><ErrorBox error={preview.error} /></div> : !preview.data?.rows.length ? (
        <EmptyState icon={<FileBarChart />} title="No rows" description="No records match these filters." />
      ) : (
        <>
          <div className="flex items-center justify-between px-5 py-2.5 text-xs text-slate-500">
            <span className="font-medium text-slate-700">{preview.data.title}</span>
            <span className="figure">{preview.data.rows.length} row(s){preview.data.rows.length > PREVIEW_ROWS ? ` · showing first ${PREVIEW_ROWS}; export for all` : ""}</span>
          </div>
          <Table className="max-h-[32rem] overflow-y-auto border-t border-slate-100">
            <THead>{preview.data.columns.map((c) => <Th key={c}>{c}</Th>)}</THead>
            <TBody>
              {preview.data.rows.slice(0, PREVIEW_ROWS).map((r, i) => (
                <tr key={i}>{r.map((v, j) => <Td key={j} className="whitespace-nowrap text-xs">{v === "" || v == null ? "—" : String(v)}</Td>)}</tr>
              ))}
            </TBody>
          </Table>
        </>
      )}
    </Card>
  );
}

export default function Reports() {
  const { can } = useAuth();
  return (
    <div>
      <PageHeader title="Analytics & Reports" description="Assessment activity at a glance, and exportable reports across skills, work, assessments and performance." />
      {can("assessments.manage", "assessments.results", "exams.review") && <AssessmentDashboard />}
      {can("reports.view") ? <ReportRunner /> : <Card><EmptyState icon={<Lock />} title="Reports unavailable" description="You do not have permission to run reports." /></Card>}
    </div>
  );
}
