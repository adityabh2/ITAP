/** Department dashboard (spec §22): skill matrix, rating and assessment trends, skill gaps and development plans. */
import { chartMotion } from "@/styles/tokens";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { useId } from "react";
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { BookOpenCheck, CheckCircle2, ClipboardList, Gauge, GraduationCap, LineChart as LineChartIcon, ListChecks, TrendingDown, Users } from "lucide-react";
import { BarList, tooltipStyle } from "@/components/charts";
import { Badge, Card, CardHeader, EmptyState, ErrorBox, Loading, ProgressBar, StatCard, StatGrid, Table, TBody, Td, Th, THead } from "@/components/ui";
import { get } from "@/services/api-client";
import { cn, fmtDate, PROFICIENCY } from "@/utils";
import { CHART, monthLabel, num } from "@/components/shared/performance";

export function TrendChart({ data, y, domain, label, format = (v: number) => num(v, 1) }: {
  data: any[]; y: string; domain?: [number, number]; label: string; format?: (v: number) => string;
}) {
  const gid = useId().replace(/:/g, "");
  if (!data.some((d) => d[y] != null)) return <EmptyState icon={<LineChartIcon />} title="No data yet" />;
  return (
    <div className="h-56 p-3" role="img" aria-label={label}>
      <ResponsiveContainer width="100%" height="100%">
        <AreaChart data={data.map((d) => ({ ...d, label: monthLabel(d.month) }))} margin={{ top: 8, right: 12, left: -20, bottom: 0 }}>
          <defs>
            <linearGradient id={`dt${gid}`} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0" stopColor="#3157e0" stopOpacity={0.28} /><stop offset="1" stopColor="#3157e0" stopOpacity={0} />
            </linearGradient>
          </defs>
          <CartesianGrid vertical={false} strokeDasharray="3 4" stroke={CHART.grid} />
          <XAxis dataKey="label" tick={{ fontSize: 11, fill: CHART.axis }} tickLine={false} axisLine={false} />
          <YAxis domain={domain ?? ["auto", "auto"]} tick={{ fontSize: 11, fill: CHART.axis }} tickLine={false} axisLine={false} />
          <Tooltip {...tooltipStyle} cursor={{ stroke: "#3157e0", strokeDasharray: "4 4", strokeOpacity: 0.5 }}
            formatter={(v: any) => [v == null ? "—" : format(Number(v)), label]} />
          <Area type="monotone" dataKey={y} stroke="#3157e0" strokeWidth={2.5} fill={`url(#dt${gid})`} connectNulls
            dot={{ r: 3, fill: "var(--card-solid)", stroke: "#3157e0", strokeWidth: 2 }} activeDot={{ r: 5, strokeWidth: 2, stroke: "var(--card-solid)" }}
            animationDuration={1200} {...chartMotion()} />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}

function LevelCell({ v }: { v?: { current: number | null; required: number; gap: number } }) {
  if (!v) return <Td className="text-center text-slate-300">·</Td>;
  return (
    <Td className={cn("text-center tabular-nums text-xs", v.gap >= 2 ? "bg-red-50 text-red-800" : v.gap === 1 ? "bg-amber-50 text-amber-800" : "text-emerald-800")}
      title={`Current ${v.current ? PROFICIENCY[v.current] : "unrated"} · required ${PROFICIENCY[v.required]}`}>
      {v.current ?? "–"}/{v.required}
    </Td>
  );
}

export function DepartmentInsights({ deptId }: { deptId: number }) {
  const q = useQuery({ queryKey: ["dashboard-department", deptId], queryFn: () => get<any>(`/dashboard/department/${deptId}`) });
  if (q.isLoading) return <Card className="mt-5"><Loading /></Card>;
  if (q.error) return <div className="mt-5"><ErrorBox error={q.error} /></div>;
  const d = q.data;
  const m = d.skill_matrix ?? { skills: [], rows: [] };
  return (
    <div className="mt-5 space-y-5">
      <StatGrid className="md:grid-cols-5">
        <StatCard icon={<Users />} label="Employees" value={d.employee_count} />
        <StatCard icon={<Gauge />} label="Assessment average (90 days)" value={d.assessment_avg != null ? `${num(d.assessment_avg)}%` : "—"} />
        <StatCard icon={<ClipboardList />} label="Pending tasks" value={d.pending_tasks} hint={`${d.awaiting_verification} awaiting verification`} />
        <StatCard icon={<TrendingDown />} label="Skill gaps" value={(d.skill_gaps ?? []).reduce((s: number, g: any) => s + g.employees, 0)} hint="Employee-skill pairs below required" />
        <StatCard icon={<BookOpenCheck />} label="Development activities" value={`${d.development.completed}/${d.development.total}`} hint="completed / total" />
      </StatGrid>

      <Card>
        <CardHeader title="Skill matrix" description="Current / required level per employee. Amber: one level short; red: two or more." />
        {!m.skills.length ? <EmptyState icon={<ListChecks />} title="No required skills" description="Set department or designation skill requirements first." /> : (
          <Table>
            <THead><Th>Employee</Th>{m.skills.map((s: string) => <Th key={s} className="text-center">{s}</Th>)}</THead>
            <TBody>
              {m.rows.map((r: any) => (
                <tr key={r.user_id}>
                  <Td><Link to={`/admin/employees/${r.user_id}`} className="font-medium text-slate-900 hover:text-accent-700">{r.name}</Link></Td>
                  {m.skills.map((s: string) => <LevelCell key={s} v={r.levels[s]} />)}
                </tr>
              ))}
            </TBody>
          </Table>
        )}
      </Card>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-3">
        <Card>
          <CardHeader title="Average monthly rating" description="Approved reviews, last six months" />
          <TrendChart data={d.rating_trend ?? []} y="average_rating" domain={[1, 5]} label="Average rating" format={(v) => num(v, 2)} />
        </Card>
        <Card>
          <CardHeader title="Assessment average" description="Evaluated attempts per month" />
          <TrendChart data={d.assessment_trend ?? []} y="average_pct" domain={[0, 100]} label="Average %" format={(v) => `${num(v, 1)}%`} />
        </Card>
        <Card>
          <CardHeader title="Largest skill gaps" description="Employees below the required level" />
          {!d.skill_gaps?.length ? <EmptyState icon={<CheckCircle2 />} title="No gaps" /> : (
            <div className="px-5 py-4">
              <BarList items={d.skill_gaps.slice(0, 8).map((g: any) => ({ label: g.skill, value: g.employees, tone: "warn" as const }))}
                format={(v) => `${v} ${v === 1 ? "employee" : "employees"}`} />
            </div>
          )}
        </Card>
      </div>

      <Card>
        <CardHeader title="Development plans" description="Active plans and recommended plans awaiting approval"
          actions={<Link to="/admin/development" className="text-sm text-accent-700 hover:underline">All plans →</Link>} />
        {!d.development_plans?.length ? <EmptyState icon={<GraduationCap />} title="No open development plans" /> : (
          <Table>
            <THead><Th>Employee</Th><Th>Plan</Th><Th>Status</Th><Th>Target</Th><Th>Progress</Th></THead>
            <TBody>
              {d.development_plans.map((p: any) => (
                <tr key={p.id}>
                  <Td>{p.employee}</Td>
                  <Td>{p.title}<div className="text-[11px] text-slate-500">{p.activities} activities</div></Td>
                  <Td>{p.status === "recommended" ? <Badge tone="amber">Awaiting approval</Badge> : <Badge tone="green">Active</Badge>}</Td>
                  <Td className="whitespace-nowrap">{fmtDate(p.target_date)}</Td>
                  <Td className="w-40"><div className="flex items-center gap-2"><ProgressBar value={p.progress} /><span className="figure w-9 text-right text-xs text-slate-500">{p.progress}%</span></div></Td>
                </tr>
              ))}
            </TBody>
          </Table>
        )}
      </Card>
    </div>
  );
}
