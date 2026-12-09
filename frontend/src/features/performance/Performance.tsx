import { CHART_TOKENS, chartMotion } from "@/styles/tokens";
import { useId, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { CalendarRange, ClipboardList, Gauge, Hourglass, ListChecks, Plus, Star, UserCheck, Users } from "lucide-react";
import { Area, AreaChart, Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { tooltipStyle } from "@/components/charts";
import {
  Button, Card, CardHeader, Checkbox, Dialog, EmptyState, ErrorBox, Field, Input, Loading, PageHeader, Select, StatCard, StatGrid,
  StatusBadge, Table, TBody, Td, Th, THead,
} from "@/components/ui";
import { get, post, qs } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { useAction, useDepartments, useEmployeeOptions } from "@/hooks/useApi";
import { currentMonth, fmtDate, pct, titleCase } from "@/utils";
import { CHART, monthLabel } from "@/components/shared/performance";

const REVIEW_STATUSES = ["pending_self", "pending_manager", "pending_approval", "approved", "published"];

export default function Performance() {
  const gid = useId().replace(/:/g, "");
  const { can } = useAuth();
  const [cycleId, setCycleId] = useState("");
  const [deptId, setDeptId] = useState("");
  const [createOpen, setCreateOpen] = useState(false);
  const depts = useDepartments();
  const cycles = useQuery({ queryKey: ["perf-cycles"], queryFn: () => get<any[]>("/performance/cycles") });
  const dash = useQuery({
    queryKey: ["perf-dashboard", cycleId, deptId],
    queryFn: () => get<any>(`/dashboard/performance${qs({ cycle_id: cycleId, department_id: deptId })}`),
  });
  const canCycles = can("performance.cycles");
  const d = dash.data;
  const selectedCycle = cycles.data?.find((c) => String(c.id) === String(cycleId || d?.cycle_id));

  return (
    <div>
      <PageHeader title="Monthly Performance"
        description="Evidence-based monthly reviews: skills, verified work, goals, assessments and learning are combined with transparent weights, then reviewed and approved."
        actions={canCycles && <Button onClick={() => setCreateOpen(true)}><Plus className="h-4 w-4" />New cycle</Button>} />

      <Card className="mb-4 grid grid-cols-1 gap-3 p-4 md:grid-cols-3">
        <Field label="Cycle">
          <Select value={cycleId} onChange={(e) => setCycleId(e.target.value)}>
            <option value="">Latest cycle with final ratings</option>
            {cycles.data?.map((c) => <option key={c.id} value={c.id}>{c.name} ({monthLabel(c.period_month)})</option>)}
          </Select>
        </Field>
        <Field label="Department">
          <Select value={deptId} onChange={(e) => setDeptId(e.target.value)}>
            <option value="">All departments</option>
            {depts.data?.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
          </Select>
        </Field>
        <div className="flex flex-wrap items-end text-sm text-slate-500">
          {!cycleId && d?.default_reason === "latest_with_ratings" && d?.period_month && (
            <span className="mr-3 text-xs">Showing {monthLabel(d.period_month)} — the most recent cycle with final ratings.</span>
          )}
          {selectedCycle && <Link to={`/admin/performance/cycles/${selectedCycle.id}`} className="text-accent-700 hover:underline">Open {selectedCycle.name} →</Link>}
        </div>
      </Card>

      {dash.isLoading ? <Loading /> : dash.error ? <ErrorBox error={dash.error} /> : d && (
        <>
          <StatGrid className="mb-4 md:grid-cols-5">
            <StatCard icon={<ClipboardList />} label="Reviews in cycle" value={d.total} />
            <StatCard icon={<UserCheck />} label="Pending self-review" value={d.pending_self_reviews} tone={d.pending_self_reviews ? "warn" : "default"} />
            <StatCard icon={<Users />} label="Pending manager review" value={d.pending_manager_reviews} tone={d.pending_manager_reviews ? "warn" : "default"} />
            <StatCard icon={<Hourglass />} label="Pending approval" value={d.pending_approval} tone={d.pending_approval ? "warn" : "default"} />
            <StatCard icon={<Gauge />} label="Completion" value={pct(d.completion_rate_pct)} hint={`${d.approved} approved · ${d.published} published`} />
          </StatGrid>
          <div className="mb-6 grid grid-cols-1 gap-4 lg:grid-cols-3">
            <Card>
              <CardHeader title="Rating distribution" description="Final ratings in the selected cycle" />
              <div className="h-64 p-3">
                {d.rating_distribution.every((x: any) => !x.count) ? <EmptyState icon={<Star />} title="No final ratings yet" /> : (
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={d.rating_distribution.map((x: any, i: number) => ({ ...x, short: String(i + 1) }))} margin={{ top: 8, right: 8, left: -20, bottom: 0 }}>
                      <defs>
                        <linearGradient id={`${gid}rd`} x1="0" y1="0" x2="0" y2="1">
                          <stop offset="0" stopColor="#3157e0" stopOpacity={1} /><stop offset="1" stopColor="#3157e0" stopOpacity={0.55} />
                        </linearGradient>
                      </defs>
                      <CartesianGrid vertical={false} strokeDasharray="3 4" stroke={CHART.grid} />
                      <XAxis dataKey="short" tick={{ fontSize: 11, fill: CHART.axis }} tickLine={false} axisLine={false} />
                      <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: CHART.axis }} tickLine={false} axisLine={false} />
                      <Tooltip {...tooltipStyle} cursor={{ fill: CHART_TOKENS.cursor }} labelFormatter={(_, p) => (p?.[0]?.payload?.rating ?? "")} />
                      <Bar dataKey="count" name="Employees" fill={`url(#${gid}rd)`} radius={[6, 6, 2, 2]} maxBarSize={36} animationDuration={1000} {...chartMotion()} />
                    </BarChart>
                  </ResponsiveContainer>
                )}
              </div>
            </Card>
            <Card>
              <CardHeader title="Rating trend" description="Average published rating per month" />
              <div className="h-64 p-3">
                {!d.rating_trend.length ? <EmptyState icon={<Star />} title="No published ratings yet" /> : (
                  <ResponsiveContainer width="100%" height="100%">
                    <AreaChart data={d.rating_trend.map((x: any) => ({ ...x, label: monthLabel(x.month) }))} margin={{ top: 8, right: 12, left: -20, bottom: 0 }}>
                      <defs>
                        <linearGradient id={`${gid}rt`} x1="0" y1="0" x2="0" y2="1">
                          <stop offset="0" stopColor="#7c5cf0" stopOpacity={0.28} /><stop offset="1" stopColor="#7c5cf0" stopOpacity={0} />
                        </linearGradient>
                      </defs>
                      <CartesianGrid vertical={false} strokeDasharray="3 4" stroke={CHART.grid} />
                      <XAxis dataKey="label" tick={{ fontSize: 11, fill: CHART.axis }} tickLine={false} axisLine={false} />
                      <YAxis domain={[1, 5]} ticks={[1, 2, 3, 4, 5]} tick={{ fontSize: 11, fill: CHART.axis }} tickLine={false} axisLine={false} />
                      <Tooltip {...tooltipStyle} cursor={{ stroke: "#7c5cf0", strokeDasharray: "4 4", strokeOpacity: 0.5 }}
                        formatter={(v: any, _n, p: any) => [`${v} (${p.payload.reviews} reviews)`, "Average rating"]} />
                      <Area type="monotone" dataKey="average_rating" stroke="#7c5cf0" strokeWidth={2.5} fill={`url(#${gid}rt)`}
                        dot={{ r: 3, fill: "var(--card-solid)", stroke: "#7c5cf0", strokeWidth: 2 }} activeDot={{ r: 5, strokeWidth: 2, stroke: "var(--card-solid)" }}
                        animationDuration={1200} {...chartMotion()} />
                    </AreaChart>
                  </ResponsiveContainer>
                )}
              </div>
            </Card>
            <Card>
              <CardHeader title="Skill-gap distribution" description="Required skills by levels below requirement" />
              <div className="h-64 p-3">
                {d.skill_gap_distribution.every((x: any) => !x.count) ? <EmptyState icon={<ListChecks />} title="No required skills configured" /> : (
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={d.skill_gap_distribution.map((x: any) => ({ ...x, label: x.gap === "0" ? "No gap" : `Gap ${x.gap}` }))} margin={{ top: 8, right: 8, left: -20, bottom: 0 }}>
                      <defs>
                        <linearGradient id={`${gid}sg`} x1="0" y1="0" x2="0" y2="1">
                          <stop offset="0" stopColor="#f59e0b" stopOpacity={1} /><stop offset="1" stopColor="#f59e0b" stopOpacity={0.55} />
                        </linearGradient>
                      </defs>
                      <CartesianGrid vertical={false} strokeDasharray="3 4" stroke={CHART.grid} />
                      <XAxis dataKey="label" tick={{ fontSize: 11, fill: CHART.axis }} tickLine={false} axisLine={false} />
                      <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: CHART.axis }} tickLine={false} axisLine={false} />
                      <Tooltip {...tooltipStyle} cursor={{ fill: CHART_TOKENS.cursor }} />
                      <Bar dataKey="count" name="Skill requirements" fill={`url(#${gid}sg)`} radius={[6, 6, 2, 2]} maxBarSize={36} animationDuration={1000} {...chartMotion()} />
                    </BarChart>
                  </ResponsiveContainer>
                )}
              </div>
            </Card>
          </div>
        </>
      )}

      <Card>
        <CardHeader title="Review cycles" description="Each cycle generates one review per in-scope employee" />
        {cycles.isLoading ? <Loading /> : cycles.error ? <div className="p-4"><ErrorBox error={cycles.error} /></div> :
          !cycles.data?.length ? (
            <EmptyState icon={<CalendarRange />} title="No review cycles yet" description="Create a monthly cycle to generate reviews for employees."
              action={canCycles ? <Button onClick={() => setCreateOpen(true)}><Plus className="h-4 w-4" />New cycle</Button> : undefined} />
          ) : (
            <Table>
              <THead><Th>Cycle</Th><Th>Month</Th><Th>Scope</Th><Th>Dates</Th><Th>Status</Th><Th>Reviews by status</Th></THead>
              <TBody>
                {cycles.data.map((c) => (
                  <tr key={c.id} className="hover:bg-slate-50/60">
                    <Td><Link to={`/admin/performance/cycles/${c.id}`} className="font-medium text-slate-900 hover:text-accent-700 hover:underline">{c.name}</Link></Td>
                    <Td>{monthLabel(c.period_month)}</Td>
                    <Td className="text-xs">{titleCase(c.scope)}</Td>
                    <Td className="whitespace-nowrap text-xs">{fmtDate(c.start_date)} – {fmtDate(c.end_date)}</Td>
                    <Td><StatusBadge status={c.status} /></Td>
                    <Td>
                      <div className="flex flex-wrap gap-1.5 text-xs">
                        <span className="text-slate-500">{c.review_count} total</span>
                        {REVIEW_STATUSES.filter((s) => c.status_counts?.[s]).map((s) => (
                          <span key={s} className="inline-flex items-center gap-1"><StatusBadge status={s} /><span className="tabular-nums">{c.status_counts[s]}</span></span>
                        ))}
                      </div>
                    </Td>
                  </tr>
                ))}
              </TBody>
            </Table>
          )}
      </Card>

      {createOpen && <CycleDialog onClose={() => setCreateOpen(false)} />}
    </div>
  );
}

function monthDefaults(m: string) {
  const [y, mo] = m.split("-").map(Number);
  const last = new Date(Date.UTC(y, mo, 0)).getUTCDate();
  return { start: `${m}-01`, end: `${m}-${String(last).padStart(2, "0")}` };
}

function CycleDialog({ onClose }: { onClose: () => void }) {
  const nav = useNavigate();
  const depts = useDepartments();
  const employees = useEmployeeOptions();
  const m0 = currentMonth();
  const md = monthDefaults(m0);
  const [f, setF] = useState({
    name: `Monthly review ${monthLabel(m0)}`, period_month: m0, scope: "organization", department_id: "",
    start_date: md.start, end_date: md.end, self_review_enabled: true, self_review_deadline: "", manager_review_deadline: "", publication_date: "",
  });
  const [userIds, setUserIds] = useState<number[]>([]);
  const [search, setSearch] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF((x) => ({ ...x, [k]: e.target.value }));
  const create = useAction((b: any) => post<any>("/performance/cycles", b), {
    success: (r: any) => `Cycle created with ${r.reviews_created} review(s)`, invalidate: [["perf-cycles"], ["perf-dashboard"]],
    onSuccess: (r: any) => nav(`/admin/performance/cycles/${r.id}`),
  });
  const filtered = useMemo(() => (employees.data ?? []).filter((u) => u.full_name.toLowerCase().includes(search.toLowerCase())), [employees.data, search]);

  const submit = () => {
    const e: Record<string, string> = {};
    if (!f.name.trim()) e.name = "Name is required";
    if (!/^\d{4}-(0[1-9]|1[0-2])$/.test(f.period_month)) e.period_month = "Use YYYY-MM";
    if (f.scope === "department" && !f.department_id) e.scope = "Choose a department";
    if (f.scope === "individual" && !userIds.length) e.scope = "Choose at least one employee";
    if (!f.start_date) e.start_date = "Required";
    if (!f.end_date) e.end_date = "Required";
    else if (f.end_date < f.start_date) e.end_date = "End date must be after start date";
    setErrors(e);
    if (Object.keys(e).length) return;
    create.mutate({
      name: f.name.trim(), period_month: f.period_month, scope: f.scope,
      department_id: f.scope === "department" ? Number(f.department_id) : null, user_ids: f.scope === "individual" ? userIds : [],
      start_date: f.start_date, end_date: f.end_date, self_review_enabled: f.self_review_enabled,
      self_review_deadline: f.self_review_enabled ? f.self_review_deadline || null : null,
      manager_review_deadline: f.manager_review_deadline || null, publication_date: f.publication_date || null,
    });
  };

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title="New review cycle" wide
      description="Creating the cycle generates a review for every active employee in scope and notifies them."
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button loading={create.isPending} onClick={submit}>Create cycle</Button></>}>
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <Field label="Name *" error={errors.name}><Input value={f.name} onChange={set("name")} /></Field>
        <Field label="Month (YYYY-MM) *" error={errors.period_month}>
          <Input type="month" value={f.period_month} onChange={(e) => {
            const v = e.target.value;
            setF((x) => (/^\d{4}-\d{2}$/.test(v) ? { ...x, period_month: v, start_date: monthDefaults(v).start, end_date: monthDefaults(v).end } : { ...x, period_month: v }));
          }} />
        </Field>
        <Field label="Scope" error={errors.scope}>
          <Select value={f.scope} onChange={set("scope")}>
            <option value="organization">Whole organization</option>
            <option value="department">One department</option>
            <option value="individual">Selected employees</option>
          </Select>
        </Field>
        {f.scope === "department" ? (
          <Field label="Department *">
            <Select value={f.department_id} onChange={set("department_id")}>
              <option value="">Select…</option>
              {depts.data?.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
            </Select>
          </Field>
        ) : <div />}
        {f.scope === "individual" && (
          <div className="md:col-span-2">
            <div className="label">Employees * <span className="font-normal text-slate-400">({userIds.length} selected)</span></div>
            <Input aria-label="Search employees" placeholder="Search…" value={search} onChange={(e) => setSearch(e.target.value)} className="mb-2" />
            <div className="max-h-48 space-y-1 overflow-y-auto rounded-md border border-slate-200 p-2">
              {filtered.map((u) => (
                <div key={u.id}>
                  <Checkbox label={<span>{u.full_name} <span className="text-xs text-slate-400">{u.email}</span></span>} checked={userIds.includes(u.id)}
                    onChange={(v) => setUserIds((cur) => (v ? [...cur, u.id] : cur.filter((x) => x !== u.id)))} />
                </div>
              ))}
              {!filtered.length && <div className="text-sm text-slate-400">No matching employees</div>}
            </div>
          </div>
        )}
        <Field label="Start date *" error={errors.start_date}><Input type="date" value={f.start_date} onChange={set("start_date")} /></Field>
        <Field label="End date *" error={errors.end_date}><Input type="date" value={f.end_date} onChange={set("end_date")} /></Field>
        <div className="md:col-span-2">
          <Checkbox label="Employees complete a self-review first" checked={f.self_review_enabled} onChange={(v) => setF((x) => ({ ...x, self_review_enabled: v }))} />
        </div>
        {f.self_review_enabled && <Field label="Self-review deadline"><Input type="date" value={f.self_review_deadline} onChange={set("self_review_deadline")} /></Field>}
        <Field label="Manager review deadline"><Input type="date" value={f.manager_review_deadline} onChange={set("manager_review_deadline")} /></Field>
        <Field label="Publication date"><Input type="date" value={f.publication_date} onChange={set("publication_date")} /></Field>
      </div>
    </Dialog>
  );
}
