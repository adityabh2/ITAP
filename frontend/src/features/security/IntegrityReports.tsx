/**
 * Integrity reports (GET /security/reports): totals, trend and breakdowns by department, employee, assessment and
 * signal type for a period. Every number comes from the server.
 */
import { useId } from "react";
import { AlertTriangle, Bot, CheckCircle2, ClipboardCheck, Eye, ShieldAlert, ShieldCheck, ShieldX } from "lucide-react";
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Card, CountUp, EmptyState, ErrorBox, Loading, PageHeader, StatCard, StatGrid, Table, TBody, Td, Th, THead } from "@/components/ui";
import { BarList, tooltipStyle } from "@/components/charts";
import { useListParams } from "@/hooks/useListParams";
import { chartMotion } from "@/styles/tokens";
import { cn, fmtDate } from "@/utils";
import { useReports } from "./api";
import { FilterBar, Panel, SignalsNote } from "./components";
import { buildQuery, defaultRange } from "./helpers";
import type { Reports } from "./types";

const HUE = { indigo: "#3157e0", amber: "#f59e0b", rose: "#f43f5e" };
const n = (v: number | null | undefined) => (v ?? 0).toLocaleString("en-IN");

export default function IntegrityReports() {
  const lp = useListParams();
  const def = defaultRange(30);
  const state = { start: lp.get("start", def.start), end: lp.get("end", def.end), department_id: lp.get("department_id"), assessment_id: lp.get("assessment_id") };
  const q = useReports(buildQuery(state, ["start", "end", "department_id", "assessment_id"]));
  const d = q.data;
  return (
    <div>
      <PageHeader title="Integrity reports" description="How integrity signals are distributed and how they were decided, for the period you choose." />
      <Card className="mb-4"><FilterBar lp={lp} show={["dates", "department", "assessment"]} defaults={def} /></Card>
      {q.isLoading ? <Loading /> : q.error ? <ErrorBox error={q.error} onRetry={() => q.refetch()} /> : !d ? null : (
        <div className={cn("space-y-4 transition-opacity", q.isPlaceholderData && "opacity-60")}>
          <StatGrid>
            <StatCard label="Incidents" value={d.totals.incidents} icon={<AlertTriangle />} />
            <StatCard label="Warnings issued" value={d.totals.warnings} icon={<ShieldAlert />} />
            <StatCard label="Automatic submissions" value={d.totals.auto_submissions} icon={<Bot />} />
            <StatCard label="Manual reviews" value={d.totals.manual_reviews} icon={<Eye />} />
          </StatGrid>
          <StatGrid>
            <StatCard label="Resolved" value={d.totals.resolved} icon={<CheckCircle2 />} tone="good" />
            <StatCard label="Unresolved" value={d.totals.unresolved} icon={<ClipboardCheck />} tone={d.totals.unresolved ? "warn" : "default"} />
            <StatCard label="False positives" value={d.totals.false_positive} icon={<ShieldCheck />} />
            <StatCard label="Confirmed" value={d.totals.confirmed} icon={<ShieldX />} tone={d.totals.confirmed ? "bad" : "default"} />
          </StatGrid>
          <SignalsNote />

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
            <Trend data={d.trend} />
            <Panel i={3} title="Signals by type" subtitle="Recorded events in the period">
              {!d.by_type.length ? <EmptyState title="No signals" /> : <BarList items={d.by_type.slice(0, 10).map((t) => ({ label: t.label, value: t.count }))} format={n} />}
            </Panel>
          </div>

          <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
            <ByDepartment rows={d.by_department} />
            <ByAssessment rows={d.by_assessment} />
          </div>
          <ByEmployee rows={d.by_employee} />
        </div>
      )}
    </div>
  );
}

function Trend({ data }: { data: Reports["trend"] }) {
  const id = useId().replace(/:/g, "");
  const rows = data.map((r) => ({ ...r, label: fmtDate(r.date).replace(/ \d{4}$/, "") }));
  const t = rows.reduce((s, r) => ({ i: s.i + r.incidents, w: s.w + r.warnings, a: s.a + r.auto_submissions }), { i: 0, w: 0, a: 0 });
  return (
    <Panel i={2} className="lg:col-span-2" title="Trend" subtitle="Per day in the selected period">
      <div className="mb-3 flex flex-wrap gap-6">
        {([["Incidents", t.i, HUE.indigo], ["Warnings", t.w, HUE.amber], ["Auto-submitted", t.a, HUE.rose]] as const).map(([l, v, c]) => (
          <div key={l}>
            <div className="flex items-center gap-1.5 text-xs text-slate-500"><span className="h-2 w-2 rounded-full" style={{ background: c }} />{l}</div>
            <div className="figure mt-0.5 text-xl font-semibold text-slate-900"><CountUp value={v} /></div>
          </div>
        ))}
      </div>
      {!rows.length ? <EmptyState title="No data for this period" /> : (
        <div className="h-56" role="img" aria-label={`Trend: ${t.i} incidents, ${t.w} warnings, ${t.a} automatic submissions`}>
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={rows} margin={{ top: 6, right: 6, bottom: 0, left: -20 }}>
              <defs>
                <linearGradient id={`ri${id}`} x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor={HUE.indigo} stopOpacity={0.28} /><stop offset="1" stopColor={HUE.indigo} stopOpacity={0} /></linearGradient>
                <linearGradient id={`rw${id}`} x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor={HUE.amber} stopOpacity={0.2} /><stop offset="1" stopColor={HUE.amber} stopOpacity={0} /></linearGradient>
              </defs>
              <CartesianGrid vertical={false} strokeDasharray="3 4" stroke="var(--grid)" />
              <XAxis dataKey="label" tick={{ fontSize: 11, fill: "var(--mut)" }} axisLine={false} tickLine={false} minTickGap={16} />
              <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: "var(--mut)" }} axisLine={false} tickLine={false} />
              <Tooltip {...tooltipStyle} cursor={{ stroke: HUE.indigo, strokeDasharray: "4 4", strokeOpacity: 0.5 }} />
              <Area type="monotone" dataKey="incidents" name="Incidents" stroke={HUE.indigo} strokeWidth={2.5} fill={`url(#ri${id})`} animationDuration={1200} {...chartMotion()} />
              <Area type="monotone" dataKey="warnings" name="Warnings" stroke={HUE.amber} strokeWidth={2} fill={`url(#rw${id})`} animationDuration={1200} animationBegin={150} {...chartMotion()} />
              <Area type="monotone" dataKey="auto_submissions" name="Auto-submitted" stroke={HUE.rose} strokeWidth={2} fill="none" strokeDasharray="5 4" animationDuration={1200} animationBegin={300} {...chartMotion()} />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      )}
    </Panel>
  );
}

function ByDepartment({ rows }: { rows: Reports["by_department"] }) {
  return (
    <Panel i={4} flush title="By department" subtitle="Incidents against attempts taken">
      {!rows.length ? <EmptyState title="No department data" /> : (
        <Table>
          <THead><Th>Department</Th><Th className="text-right">Attempts</Th><Th className="text-right">Incidents</Th><Th className="text-right">Per attempt</Th></THead>
          <TBody>
            {rows.map((r) => (
              <tr key={r.department_id ?? "none"}>
                <Td>{r.department ?? <span className="text-slate-400">No department</span>}</Td>
                <Td className="figure text-right">{n(r.attempts)}</Td>
                <Td className="figure text-right font-semibold">{n(r.incidents)}</Td>
                <Td className="figure text-right text-slate-600">{r.rate == null ? "—" : r.rate.toFixed(2)}</Td>
              </tr>
            ))}
          </TBody>
        </Table>
      )}
    </Panel>
  );
}

function ByAssessment({ rows }: { rows: Reports["by_assessment"] }) {
  return (
    <Panel i={5} flush title="By assessment">
      {!rows.length ? <EmptyState title="No assessment data" /> : (
        <Table>
          <THead><Th>Assessment</Th><Th className="text-right">Attempts</Th><Th className="text-right">Incidents</Th><Th className="text-right">Auto-submitted</Th><Th className="text-right">Confirmed</Th></THead>
          <TBody>
            {rows.map((r) => (
              <tr key={r.assessment_id}>
                <Td><div className="max-w-[240px] truncate">{r.assessment}</div></Td>
                <Td className="figure text-right">{n(r.attempts)}</Td>
                <Td className="figure text-right font-semibold">{n(r.incidents)}</Td>
                <Td className="figure text-right">{n(r.auto_submissions)}</Td>
                <Td className={cn("figure text-right", r.confirmed ? "text-rose-700" : "text-slate-500")}>{n(r.confirmed)}</Td>
              </tr>
            ))}
          </TBody>
        </Table>
      )}
    </Panel>
  );
}

function ByEmployee({ rows }: { rows: Reports["by_employee"] }) {
  return (
    <Panel i={6} flush title="Employees with the most incidents" subtitle="Top 20. Incident counts are signals; only confirmed cases reflect a reviewer's decision.">
      {!rows.length ? <EmptyState title="No incidents in this period" /> : (
        <Table>
          <THead><Th>Employee</Th><Th>Department</Th><Th className="text-right">Incidents</Th><Th className="text-right">High severity</Th><Th className="text-right">Confirmed</Th></THead>
          <TBody>
            {rows.map((r) => (
              <tr key={r.user_id}>
                <Td className="font-medium text-slate-900">{r.employee}</Td>
                <Td className="text-xs">{r.department ?? "—"}</Td>
                <Td className="figure text-right font-semibold">{n(r.incidents)}</Td>
                <Td className={cn("figure text-right", r.high ? "text-rose-700" : "text-slate-500")}>{n(r.high)}</Td>
                <Td className={cn("figure text-right", r.confirmed ? "text-rose-700" : "text-slate-500")}>{n(r.confirmed)}</Td>
              </tr>
            ))}
          </TBody>
        </Table>
      )}
    </Panel>
  );
}
