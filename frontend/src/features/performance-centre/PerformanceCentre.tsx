/** Employee Performance & Examination Tracking Centre (TALVO brief §19): every employee, any week, score matrix. */
import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { toast } from "sonner";
import { ArrowDown, ArrowUp, ArrowUpDown, CalendarDays, ChevronLeft, ChevronRight, Download, Grid3x3, Search, Users } from "lucide-react";
import { Badge, Button, Card, DataPagination, ErrorBox, Field, Input, PageHeader, ProgressBar, Select, StatCard, StatGrid, Table, TableEmpty, TableLoading, TBody, Td, Th, THead } from "@/components/ui";
import { useDepartments, useSkills } from "@/hooks/useApi";
import { toggleSort, useListParams, useSearchParam } from "@/hooks/useListParams";
import { download, get, qs } from "@/services/api-client";
import { cn } from "@/utils";
import { PersonAvatar } from "@/features/employees/PersonAvatar";
import { HEAT_LEVELS, heat, monthLabel, pct, shiftMonth, statusOf, trendOf, weekLabel, when,
  type EmployeesOut, type MatrixOut, type Person, type Trend, type WeeklyOut } from "./centre";

const BASE = "/performance-centre";
type View = "employees" | "weekly" | "matrix";
const VIEWS: { key: View; label: string; icon: typeof Users }[] = [
  { key: "employees", label: "All employees", icon: Users },
  { key: "weekly", label: "Weekly", icon: CalendarDays },
  { key: "matrix", label: "Score matrix", icon: Grid3x3 },
];
const SHARED = ["q", "department_id", "module_id", "assessment_id"];
const PEOPLE = ["designation_id", "skill_id", "user_id", "start", "end", "status", "trend", "min_score", "max_score"];
const MORE = ["module_id", "assessment_id", "trend", "min_score", "max_score"];

export function Who({ p, link = true }: { p: Person; link?: boolean }) {
  const body = (
    <span className="flex min-w-0 items-center gap-2.5">
      <PersonAvatar name={p.name} seed={p.id} size="sm" />
      <span className="min-w-0">
        <span className="block truncate font-medium text-slate-900">{p.name}</span>
        <span className="block truncate text-xs text-slate-500">{p.employee_code ?? `ID ${p.id}`}{p.designation ? ` · ${p.designation}` : ""}</span>
      </span>
    </span>
  );
  return link ? <Link to={`/admin/results/employees/${p.id}`} className="rounded-control focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-500 hover:[&_.font-medium]:text-accent-700">{body}</Link> : body;
}

export function Score({ v, bar }: { v: number | null; bar?: boolean }) {
  if (v == null) return <span className="text-slate-400" title="No evaluated examinations">—</span>;
  return (
    <span className="inline-flex min-w-[4.5rem] flex-col gap-1 align-middle">
      <span className="tabular-nums font-medium text-slate-900">{pct(v)}</span>
      {bar && <ProgressBar value={v} tone={v < 50 ? "red" : v < 70 ? "amber" : "accent"} />}
    </span>
  );
}

export function TrendBadge({ t }: { t: Trend }) {
  const x = trendOf(t);
  return t ? <Badge tone={x.tone}><span aria-hidden className="mr-1">{x.arrow}</span>{x.label}</Badge> : <span className="text-xs text-slate-400">{x.label}</span>;
}

export function Change({ v }: { v: number | null }) {
  if (v == null) return <span className="text-slate-400">—</span>;
  return <span className={cn("tabular-nums font-medium", v > 0 ? "text-emerald-700" : v < 0 ? "text-red-700" : "text-slate-600")}>{v > 0 ? "+" : ""}{Number(v.toFixed(1))}</span>;
}

export function SortTh({ k, sort, onSort, children, className, first }: { first?: "asc"; k: string; sort: string; onSort: (v: string) => void; children: ReactNode; className?: string }) {
  const dir = sort === k ? "ascending" : sort === `-${k}` ? "descending" : "none";
  const Icon = dir === "ascending" ? ArrowUp : dir === "descending" ? ArrowDown : ArrowUpDown;
  return (
    <th scope="col" aria-sort={dir} className={cn("th", className)}>
      <button type="button" onClick={() => onSort(toggleSort(sort, k, k !== "name" && first !== "asc"))}
        className="inline-flex items-center gap-1 rounded-sm hover:text-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-500">
        {children}<Icon aria-hidden className={cn("h-3 w-3", dir === "none" ? "opacity-40" : "text-accent-600")} />
      </button>
    </th>
  );
}

function Stepper({ label, onPrev, onNext, onToday, todayLabel, disableToday }: { label: string; onPrev: () => void; onNext: () => void; onToday: () => void; todayLabel: string; disableToday: boolean }) {
  return (
    <div className="flex items-center gap-1.5">
      <Button size="sm" variant="secondary" aria-label="Previous" onClick={onPrev}><ChevronLeft className="h-4 w-4" /></Button>
      <span aria-live="polite" className="min-w-[11rem] text-center text-sm font-semibold tabular-nums text-slate-900">{label}</span>
      <Button size="sm" variant="secondary" aria-label="Next" onClick={onNext}><ChevronRight className="h-4 w-4" /></Button>
      <Button size="sm" variant="ghost" disabled={disableToday} onClick={onToday}>{todayLabel}</Button>
    </div>
  );
}

export default function PerformanceCentre() {
  const lp = useListParams();
  const view = (VIEWS.find((v) => v.key === lp.get("view"))?.key ?? "employees") as View;
  const [term, setTerm] = useSearchParam(lp);
  const depts = useDepartments();
  const options = useQuery({ queryKey: ["performance-centre", "options"], staleTime: 60_000,
    queryFn: () => get<{ modules: { id: number; name: string }[]; examinations: { id: number; name: string }[] }>(`${BASE}/options`) });
  const [exporting, setExporting] = useState(false);
  const designations = useQuery({ queryKey: ["opt-designations"], queryFn: () => get<any>("/designations"), staleTime: 300_000 });
  const skills = useSkills();
  const [more, setMore] = useState(() => MORE.some((k) => lp.get(k)));

  const shared = Object.fromEntries(SHARED.map((k) => [k, lp.get(k)]));
  const paging = { page: lp.query.page, page_size: lp.query.page_size };
  const sort = lp.get("sort", "name");
  const params: Record<string, unknown> = view === "employees"
    ? { ...shared, ...Object.fromEntries(PEOPLE.map((k) => [k, lp.get(k)])), sort: sort.replace(/^-/, ""), order: sort.startsWith("-") ? "desc" : "asc" }
    : view === "weekly" ? { ...shared, week: lp.get("week") }
      : { ...shared, granularity: lp.get("granularity", "week"), month: lp.get("month"), year: lp.get("year") };
  const path = `${BASE}/${view}`;
  const q = useQuery({ queryKey: ["performance-centre", view, params, paging], queryFn: () => get<any>(`${path}${qs({ ...params, ...paging })}`),
    // Keep the last answer while filters or pages change - but never across views, whose answers have different shapes.
    placeholderData: (prev, prevQuery) => (prevQuery?.queryKey[1] === view ? prev : undefined) });

  // The export carries every row that matches the filters on screen, not just this page.
  const exportCsv = async () => {
    setExporting(true);
    try { await download(`${path}${qs({ ...params, format: "csv" })}`, `talvo-${view}.csv`); }
    catch (e) { toast.error((e as Error).message); }
    finally { setExporting(false); }
  };
  const filtered = [...SHARED, ...PEOPLE].some((k) => lp.get(k));

  return (
    <div>
      <PageHeader title="Employee Performance"
        description="Averages use evaluated examinations only. Pending and missed examinations are never counted as zero."
        actions={<Button variant="secondary" onClick={exportCsv} loading={exporting}><Download className="h-4 w-4" />Export CSV</Button>} />

      <div role="tablist" aria-label="View" className="mb-4 inline-flex rounded-card border border-slate-200 bg-white p-1 shadow-sm">
        {VIEWS.map((v) => (
          <button key={v.key} role="tab" type="button" aria-selected={view === v.key}
            onClick={() => lp.set({ view: v.key === "employees" ? "" : v.key, sort: "", page_size: lp.get("page_size") })}
            className={cn("inline-flex items-center gap-1.5 rounded-control px-3 py-1.5 text-sm font-medium transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-500",
              view === v.key ? "bg-accent-600 text-white shadow-sm" : "text-slate-600 hover:bg-slate-100 hover:text-slate-900")}>
            <v.icon aria-hidden className="h-4 w-4" />{v.label}
          </button>
        ))}
      </div>

      <Card className="mb-4 p-4">
        <div className="flex flex-wrap items-end gap-3">
          <Field label="Search" className="min-w-[14rem] flex-1">
            <div className="relative">
              <Search aria-hidden className="pointer-events-none absolute left-2.5 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
              <Input className="pl-8" placeholder="Name, e-mail or employee ID" value={term} onChange={(e) => setTerm(e.target.value)} />
            </div>
          </Field>
          <Field label="Department">
            <Select value={lp.get("department_id")} onChange={(e) => lp.set({ department_id: e.target.value })}>
              <option value="">All departments</option>
              {(depts.data ?? []).map((d: any) => <option key={d.id} value={d.id}>{d.name}</option>)}
            </Select>
          </Field>
          {view === "employees" && (
            <>
              <Field label="Designation">
                <Select value={lp.get("designation_id")} onChange={(e) => lp.set({ designation_id: e.target.value })}>
                  <option value="">All designations</option>
                  {((Array.isArray(designations.data) ? designations.data : designations.data?.items) ?? []).map((d: any) => <option key={d.id} value={d.id}>{d.name}</option>)}
                </Select>
              </Field>
              <Field label="Skill">
                <Select value={lp.get("skill_id")} onChange={(e) => lp.set({ skill_id: e.target.value })}>
                  <option value="">All skills</option>
                  {(skills.data ?? []).map((x: any) => <option key={x.id} value={x.id}>{x.name}</option>)}
                </Select>
              </Field>
              <Field label="Status">
                <Select value={lp.get("status")} onChange={(e) => lp.set({ status: e.target.value })}>
                  <option value="">Any status</option>
                  {["attention", "pending", "active", "no_exams"].map((x) => <option key={x} value={x}>{statusOf(x).label}</option>)}
                </Select>
              </Field>
              <Field label="From"><Input type="date" value={lp.get("start")} max={lp.get("end") || undefined} onChange={(e) => lp.set({ start: e.target.value })} /></Field>
              <Field label="To"><Input type="date" value={lp.get("end")} min={lp.get("start") || undefined} onChange={(e) => lp.set({ end: e.target.value })} /></Field>
            </>
          )}
          {more && <>
          <Field label="Module">
            <Select value={lp.get("module_id")} onChange={(e) => lp.set({ module_id: e.target.value })}>
              <option value="">All modules</option>
              {(options.data?.modules ?? []).map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
            </Select>
          </Field>
          <Field label="Examination">
            <Select value={lp.get("assessment_id")} onChange={(e) => lp.set({ assessment_id: e.target.value })}>
              <option value="">All examinations</option>
              {(options.data?.examinations ?? []).map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
            </Select>
          </Field>
          {view === "employees" && <>
              <Field label="Trend">
                <Select value={lp.get("trend")} onChange={(e) => lp.set({ trend: e.target.value })}>
                  <option value="">Any trend</option>
                  {(["improving", "stable", "declining"] as const).map((t) => <option key={t} value={t}>{trendOf(t).label}</option>)}
                </Select>
              </Field>
              <Field label="Score from %"><Input type="number" min={0} max={100} className="w-24" value={lp.get("min_score")} onChange={(e) => lp.set({ min_score: e.target.value })} /></Field>
              <Field label="Score to %"><Input type="number" min={0} max={100} className="w-24" value={lp.get("max_score")} onChange={(e) => lp.set({ max_score: e.target.value })} /></Field>
          </>}
          </>}
          <Button variant="ghost" aria-expanded={more} onClick={() => setMore((m) => !m)}>{more ? "Fewer filters" : "More filters"}</Button>
          {filtered && <Button variant="ghost" onClick={() => { setTerm(""); lp.set(Object.fromEntries([...SHARED, ...PEOPLE].map((k) => [k, ""]))); }}>Clear filters</Button>}
        </div>
      </Card>

      {q.error ? <ErrorBox error={q.error} onRetry={() => q.refetch()} /> : (
        <div className={cn("transition-opacity duration-200", q.isPlaceholderData && "opacity-60")} aria-busy={q.isFetching}>
          {view === "employees" && <EmployeesView d={q.data as EmployeesOut | undefined} loading={q.isLoading} sort={sort} onSort={(v) => lp.set({ sort: v === "name" ? "" : v })} pager={lp.pager} />}
          {view === "weekly" && <WeeklyView d={q.data as WeeklyOut | undefined} loading={q.isLoading} setWeek={(w) => lp.set({ week: w })} pager={lp.pager} />}
          {view === "matrix" && <MatrixView d={q.data as MatrixOut | undefined} loading={q.isLoading} lp={lp} />}
        </div>
      )}
    </div>
  );
}

type Pager = ReturnType<typeof useListParams>["pager"];

function EmployeesView({ d, loading, sort, onSort, pager }: { d?: EmployeesOut; loading: boolean; sort: string; onSort: (v: string) => void; pager: Pager }) {
  const s = d?.summary;
  const h = (k: string, label: string, cls?: string) => <SortTh k={k} sort={sort} onSort={onSort} className={cls}>{label}</SortTh>;
  return (
    <>
      <StatGrid className="mb-4">
        <StatCard loading={loading} label="Employees" value={s?.employees ?? 0} hint="matching the filters" />
        <StatCard loading={loading} label="Average score" value={s?.average == null ? "—" : pct(s.average)} hint={`from ${s?.evaluated ?? 0} evaluated examination${s?.evaluated === 1 ? "" : "s"}`} />
        <StatCard loading={loading} label="Completed" value={s?.completed ?? 0} tone="good" />
        <StatCard loading={loading} label="Pending" value={s?.pending ?? 0} tone={s?.pending ? "warn" : "default"} />
        <StatCard loading={loading} label="Missed" value={s?.missed ?? 0} tone={s?.missed ? "bad" : "default"} />
        <StatCard loading={loading} label="Need attention" value={s?.attention ?? 0} tone={s?.attention ? "bad" : "default"}
          hint={d ? `below ${d.rules.attention_below}% or ${d.rules.attention_missed}+ missed` : undefined} />
      </StatGrid>
      <Card className="overflow-hidden">
        <Table sticky>
          <THead>
            {h("name", "Employee", "min-w-[15rem]")}{h("department", "Department")}{h("total", "Exams", "text-right")}{h("completed", "Completed", "text-right")}
            {h("pending", "Pending", "text-right")}{h("missed", "Missed", "text-right")}{h("average", "Average")}{h("highest", "Highest", "text-right")}
            {h("lowest", "Lowest", "text-right")}{h("this_week", "This week", "text-right")}{h("last_week", "Last week", "text-right")}{h("month", "This month", "text-right")}
            <Th>Trend</Th>{h("last_exam_at", "Last exam")}<Th>Status</Th><Th><span className="sr-only">Open</span></Th>
          </THead>
          <TBody>
            {loading ? <TableLoading cols={16} rows={8} /> : !d?.items.length ? (
              <TableEmpty colSpan={16} icon={<Users />} title="No employees match" description="Change or clear the filters to see more people." />
            ) : d.items.map((r) => {
              const st = statusOf(r.status);
              return (
                <tr key={r.id}>
                  <Td><Who p={r} /></Td>
                  <Td className="text-slate-600">{r.department ?? "—"}</Td>
                  <Td className="text-right tabular-nums">{r.total}</Td>
                  <Td className="text-right tabular-nums">{r.completed}</Td>
                  <Td className={cn("text-right tabular-nums", r.pending + r.in_progress > 0 && "font-medium text-amber-700")}>{r.pending + r.in_progress}</Td>
                  <Td className={cn("text-right tabular-nums", r.missed > 0 && "font-medium text-red-700")}>{r.missed}</Td>
                  <Td><Score v={r.average} bar /><span className="sr-only"> from {r.evaluated} evaluated</span></Td>
                  <Td className="text-right tabular-nums">{pct(r.highest)}</Td>
                  <Td className="text-right tabular-nums">{pct(r.lowest)}</Td>
                  <Td className="text-right tabular-nums">{pct(r.this_week)}</Td>
                  <Td className="text-right tabular-nums">{pct(r.last_week)}</Td>
                  <Td className="text-right tabular-nums">{pct(r.month)}</Td>
                  <Td><TrendBadge t={r.trend} /></Td>
                  <Td className="whitespace-nowrap text-slate-600">{when(r.last_exam_at, false)}</Td>
                  <Td><Badge tone={st.tone}>{st.label}</Badge></Td>
                  <Td><Link to={`/admin/results/employees/${r.id}`} className="whitespace-nowrap text-sm font-medium text-accent-700 hover:underline">View details<span className="sr-only"> for {r.name}</span></Link></Td>
                </tr>
              );
            })}
          </TBody>
        </Table>
        <DataPagination {...pager(d?.total ?? 0)} noun="employees" />
      </Card>
    </>
  );
}

function WeeklyView({ d, loading, setWeek, pager }: { d?: WeeklyOut; loading: boolean; setWeek: (w: string) => void; pager: Pager }) {
  return (
    <Card className="overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 px-4 py-3">
        {d ? <Stepper label={weekLabel(d.week_start, d.week_end)} onPrev={() => setWeek(d.previous_week)} onNext={() => setWeek(d.next_week)}
          onToday={() => setWeek("")} todayLabel="This week" disableToday={d.week_start === d.current_week} /> : <span className="h-8" />}
        <label className="flex items-center gap-2 text-xs text-slate-500">Jump to a week
          <Input type="date" aria-label="Any date in the week" className="w-auto" value={d?.week_start ?? ""} onChange={(e) => e.target.value && setWeek(e.target.value)} />
        </label>
      </div>
      <Table sticky>
        <THead>
          <Th className="min-w-[15rem]">Employee</Th><Th>Department</Th><Th className="text-right">Assigned</Th><Th className="text-right">Completed</Th>
          <Th className="text-right">Pending</Th><Th className="text-right">Missed</Th><Th className="text-right">Marks</Th><Th>Average</Th>
          <Th className="text-right">Previous week</Th><Th className="text-right">Change</Th>
        </THead>
        <TBody>
          {loading ? <TableLoading cols={10} rows={8} /> : !d?.items.length ? (
            <TableEmpty colSpan={10} icon={<CalendarDays />} title="No employees match" description="Change or clear the filters to see more people." />
          ) : d.items.map((r) => (
            <tr key={r.id} className={cn(!r.assigned && "text-slate-400")}>
              <Td><Who p={r} /></Td>
              <Td className="text-slate-600">{r.department ?? "—"}</Td>
              <Td className="text-right tabular-nums">{r.assigned}</Td>
              <Td className="text-right tabular-nums">{r.completed}</Td>
              <Td className={cn("text-right tabular-nums", r.pending > 0 && "font-medium text-amber-700")}>{r.pending}</Td>
              <Td className={cn("text-right tabular-nums", r.missed > 0 && "font-medium text-red-700")}>{r.missed}</Td>
              <Td className="text-right tabular-nums">{r.evaluated ? `${r.marks} / ${r.max_marks}` : "—"}</Td>
              <Td><Score v={r.average} bar /></Td>
              <Td className="text-right tabular-nums">{pct(r.previous)}</Td>
              <Td className="text-right"><Change v={r.change} /></Td>
            </tr>
          ))}
        </TBody>
      </Table>
      <DataPagination {...pager(d?.total ?? 0)} noun="employees" />
    </Card>
  );
}

function MatrixView({ d, loading, lp }: { d?: MatrixOut; loading: boolean; lp: ReturnType<typeof useListParams> }) {
  const g = (d?.granularity ?? lp.get("granularity", "week")) as MatrixOut["granularity"];
  const nowMonth = new Date().toISOString().slice(0, 7);
  const month = lp.get("month") || d?.columns[Math.min(1, (d?.columns.length ?? 1) - 1)]?.start.slice(0, 7) || nowMonth;
  const year = Number(lp.get("year")) || Number(d?.columns[0]?.end.slice(0, 4)) || new Date().getFullYear();
  const cols = d?.columns ?? [];
  return (
    <Card className="overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 px-4 py-3">
        <div role="radiogroup" aria-label="Period" className="inline-flex rounded-control border border-slate-200 p-0.5">
          {(["week", "month", "quarter"] as const).map((k) => (
            <button key={k} role="radio" type="button" aria-checked={g === k} onClick={() => lp.set({ granularity: k === "week" ? "" : k })}
              className={cn("rounded-[5px] px-2.5 py-1 text-xs font-semibold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-500",
                g === k ? "bg-slate-900 text-white" : "text-slate-600 hover:bg-slate-100")}>
              {k === "week" ? "Weekly" : k === "month" ? "Monthly" : "Quarterly"}
            </button>
          ))}
        </div>
        {g === "week"
          ? <Stepper label={monthLabel(month)} onPrev={() => lp.set({ month: shiftMonth(month, -1) })} onNext={() => lp.set({ month: shiftMonth(month, 1) })}
              onToday={() => lp.set({ month: "" })} todayLabel="This month" disableToday={!lp.get("month")} />
          : <Stepper label={String(year)} onPrev={() => lp.set({ year: year - 1 })} onNext={() => lp.set({ year: year + 1 })}
              onToday={() => lp.set({ year: "" })} todayLabel="This year" disableToday={!lp.get("year")} />}
      </div>
      <Table sticky>
        <THead>
          <Th className="min-w-[15rem]">Employee</Th>
          {cols.map((c) => <Th key={c.start} className="whitespace-nowrap text-center">{c.label}</Th>)}
          <Th className="whitespace-nowrap text-center">{d ? `${d.overall_label} average` : "Average"}</Th>
        </THead>
        <TBody>
          {loading ? <TableLoading cols={cols.length + 2 || 7} rows={8} /> : !d?.items.length ? (
            <TableEmpty colSpan={cols.length + 2} icon={<Grid3x3 />} title="No employees match" description="Change or clear the filters to see more people." />
          ) : d.items.map((r) => (
            <tr key={r.id}>
              <Td><Who p={r} /></Td>
              {r.cells.map((c, i) => <HeatCell key={cols[i].start} v={c.average} n={c.count} period={cols[i].label} />)}
              <HeatCell v={r.overall} n={r.overall_count} period={d.overall_label} strong />
            </tr>
          ))}
        </TBody>
      </Table>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 border-t border-slate-100 px-4 py-2.5 text-xs text-slate-600">
        <span className="font-semibold text-slate-500">Key</span>
        {HEAT_LEVELS.map((l) => <span key={l.level} className="inline-flex items-center gap-1.5"><span aria-hidden className={cn("h-3 w-3 rounded-sm ring-1 ring-inset ring-black/5", l.cls)} />{l.label}</span>)}
      </div>
      <DataPagination {...lp.pager(d?.total ?? 0)} noun="employees" />
    </Card>
  );
}

function HeatCell({ v, n, period, strong }: { v: number | null; n: number; period: string; strong?: boolean }) {
  const hc = heat(v);
  const tip = v == null ? `${period}: no evaluated examinations` : `${period}: ${pct(v)} from ${n} evaluated examination${n === 1 ? "" : "s"} — ${hc.label}`;
  return (
    <td className="td p-1 text-center" title={tip}>
      <span className={cn("block rounded-control px-2 py-1.5 text-sm tabular-nums transition-transform duration-150 hover:scale-[1.04]", hc.cls, strong && "font-semibold ring-1 ring-inset ring-black/10")}>
        {pct(v)}<span className="sr-only"> — {tip}</span>
      </span>
    </td>
  );
}
