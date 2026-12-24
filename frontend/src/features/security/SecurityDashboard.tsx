/** Security overview (GET /security/overview): live load, open incidents, integrity status mix, trend and recent incidents. */
import { useId } from "react";
import { Link } from "react-router-dom";
import { AlertTriangle, Activity, ClipboardCheck, Eye, MicOff, PauseCircle, Users, VideoOff, WifiOff } from "lucide-react";
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Hero3D } from "@/components/dashboard";
import { Card, CountUp, EmptyState, ErrorBox, Loading, StatCard, StatGrid, Table, TBody, Td, Th, THead } from "@/components/ui";
import { BarList, tooltipStyle } from "@/components/charts";
import { useListParams } from "@/hooks/useListParams";
import { cn, fmtDate, fmtDateTime } from "@/utils";
import { chartMotion } from "@/styles/tokens";
import { useOverview } from "./api";
import { FilterBar, IncidentStatusBadge, Panel, SeverityBadge, SignalsNote } from "./components";
import { INTEGRITY_META, INTEGRITY_STATUSES, buildQuery, defaultRange } from "./helpers";

const HUE = { indigo: "#3157e0", rose: "#f43f5e", amber: "#f59e0b" };

export default function SecurityDashboard() {
  const lp = useListParams();
  const def = defaultRange(30);
  const state = { start: lp.get("start", def.start), end: lp.get("end", def.end), department_id: lp.get("department_id") };
  const q = useOverview(buildQuery(state, ["start", "end", "department_id"]));
  const d = q.data;
  return (
    <div>
      <Hero3D inPage title={!d ? "" : d.kpis.active_attempts ? `${d.kpis.active_attempts} ${d.kpis.active_attempts === 1 ? "person is" : "people are"} taking an examination` : "Nobody is taking an examination now"}
        text={!d ? undefined : d.kpis.open_incidents ? `${d.kpis.open_incidents} ${d.kpis.open_incidents === 1 ? "incident needs" : "incidents need"} a decision.` : "No incident is waiting for a decision."}
        ring={{ value: d && d.kpis.resolved + d.kpis.open_incidents ? Math.round((d.kpis.resolved / (d.kpis.resolved + d.kpis.open_incidents)) * 100) : null, label: "incidents resolved" }}
        facts={d ? [{ label: "taking one now", value: d.kpis.active_attempts, to: "/admin/security/live" }, { label: "paused now", value: d.kpis.paused_now, to: "/admin/security/live" }] : []} />
      <SignalsNote className="my-4" />
      <Card className="mb-4"><FilterBar lp={lp} show={["dates", "department"]} defaults={def} /></Card>
      {q.isLoading ? <Loading /> : q.error ? <ErrorBox error={q.error} onRetry={() => q.refetch()} /> : !d ? null : (
        <div className={cn("space-y-4 transition-opacity", q.isPlaceholderData && "opacity-60")}>
          <StatGrid>
            <StatCard label="Examinations open" value={d.kpis.active_exams} icon={<ClipboardCheck />} hint="Right now" />
            <StatCard label="People taking one now" value={d.kpis.active_attempts} icon={<Users />} hint={`${d.kpis.proctored_active.toLocaleString("en-IN")} proctored`} />
            <StatCard label="Open incidents" value={d.kpis.open_incidents} icon={<AlertTriangle />} tone={d.kpis.open_incidents ? "warn" : "default"}
              hint={`${d.kpis.high_open.toLocaleString("en-IN")} high severity, ${d.kpis.resolved.toLocaleString("en-IN")} resolved in the period`} />
            <StatCard label="Waiting for review" value={d.kpis.needs_review_attempts} icon={<Eye />} tone={d.kpis.needs_review_attempts ? "bad" : "default"}
              hint={`${d.kpis.auto_submissions.toLocaleString("en-IN")} submitted automatically`} />
          </StatGrid>
          <StatGrid>
            <StatCard label="Paused now" value={d.kpis.paused_now} icon={<PauseCircle />} tone={d.kpis.paused_now ? "warn" : "default"} hint="Camera or microphone is off" />
            <StatCard label="No signal now" value={d.kpis.silent_now} icon={<WifiOff />} tone={d.kpis.silent_now ? "warn" : "default"} hint="The exam page went quiet" />
            <StatCard label="Camera interruptions" value={d.kpis.camera_interruptions} icon={<VideoOff />} hint="In the period" />
            <StatCard label="Microphone interruptions" value={d.kpis.microphone_interruptions} icon={<MicOff />} hint="In the period" />
          </StatGrid>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
            <Trend data={d.trend} />
            <StatusMix breakdown={d.status_breakdown} />
          </div>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
            <Panel i={6} title="Signals by type" subtitle="Recorded events in the period">
              {!d.by_type.length ? <EmptyState title="No signals" description="Nothing was recorded in this period." /> : (
                <BarList items={d.by_type.slice(0, 8).map((t) => ({ label: t.label, value: t.count }))} format={(v) => v.toLocaleString("en-IN")} />
              )}
            </Panel>
            <Panel i={7} flush className="lg:col-span-2" title="Recent incidents" subtitle="Latest signals in your scope"
              actions={<Link to="/admin/security/incidents" className="text-xs font-medium text-accent-700 hover:underline">All incidents</Link>}>
              {!d.recent.length ? <EmptyState title="No incidents" description="No incidents were raised in this period." /> : (
                <Table>
                  <THead><Th>Signal</Th><Th>Employee</Th><Th>Severity</Th><Th>Status</Th><Th>When</Th></THead>
                  <TBody>
                    {d.recent.map((i) => (
                      <tr key={i.id}>
                        <Td><Link to={`/admin/security/incidents/${i.id}`} className="font-medium text-slate-900 hover:text-accent-700 hover:underline">{i.label}</Link>
                          <div className="text-[11px] text-slate-500">{i.assessment ?? "—"}</div></Td>
                        <Td>{i.employee ?? "—"}</Td>
                        <Td><SeverityBadge severity={i.severity} /></Td>
                        <Td><IncidentStatusBadge status={i.status} /></Td>
                        <Td className="whitespace-nowrap text-xs">{fmtDateTime(i.at)}</Td>
                      </tr>
                    ))}
                  </TBody>
                </Table>
              )}
            </Panel>
          </div>
        </div>
      )}
    </div>
  );
}

function Trend({ data }: { data: { date: string; incidents: number; high: number; auto_submissions: number }[] }) {
  const id = useId().replace(/:/g, "");
  const rows = data.map((r) => ({ ...r, label: fmtDate(r.date).replace(/ \d{4}$/, "") }));
  const totals = rows.reduce((s, r) => ({ i: s.i + r.incidents, h: s.h + r.high, a: s.a + r.auto_submissions }), { i: 0, h: 0, a: 0 });
  return (
    <Panel i={4} className="lg:col-span-2" title="Incident trend" subtitle="Per day in the selected period">
      <div className="mb-3 flex flex-wrap gap-6">
        {([["Incidents", totals.i, HUE.indigo], ["High severity", totals.h, HUE.rose], ["Auto-submitted", totals.a, HUE.amber]] as const).map(([l, v, c]) => (
          <div key={l}>
            <div className="flex items-center gap-1.5 text-xs text-slate-500"><span className="h-2 w-2 rounded-full" style={{ background: c }} />{l}</div>
            <div className="figure mt-0.5 text-xl font-semibold text-slate-900"><CountUp value={v} /></div>
          </div>
        ))}
      </div>
      {!rows.length ? <EmptyState title="No data for this period" /> : (
        <div className="h-56" role="img" aria-label={`Incident trend: ${totals.i} incidents, ${totals.h} high severity, ${totals.a} automatic submissions`}>
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={rows} margin={{ top: 6, right: 6, bottom: 0, left: -20 }}>
              <defs>
                <linearGradient id={`ti${id}`} x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor={HUE.indigo} stopOpacity={0.28} /><stop offset="1" stopColor={HUE.indigo} stopOpacity={0} /></linearGradient>
                <linearGradient id={`th${id}`} x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor={HUE.rose} stopOpacity={0.2} /><stop offset="1" stopColor={HUE.rose} stopOpacity={0} /></linearGradient>
              </defs>
              <CartesianGrid vertical={false} strokeDasharray="3 4" stroke="var(--grid)" />
              <XAxis dataKey="label" tick={{ fontSize: 11, fill: "var(--mut)" }} axisLine={false} tickLine={false} minTickGap={16} />
              <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: "var(--mut)" }} axisLine={false} tickLine={false} />
              <Tooltip {...tooltipStyle} cursor={{ stroke: HUE.indigo, strokeDasharray: "4 4", strokeOpacity: 0.5 }} />
              <Area type="monotone" dataKey="incidents" name="Incidents" stroke={HUE.indigo} strokeWidth={2.5} fill={`url(#ti${id})`} animationDuration={1200} {...chartMotion()} />
              <Area type="monotone" dataKey="high" name="High severity" stroke={HUE.rose} strokeWidth={2} fill={`url(#th${id})`} animationDuration={1200} animationBegin={150} {...chartMotion()} />
              <Area type="monotone" dataKey="auto_submissions" name="Auto-submitted" stroke={HUE.amber} strokeWidth={2} fill="none" strokeDasharray="5 4" animationDuration={1200} animationBegin={300} {...chartMotion()} />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      )}
    </Panel>
  );
}

function StatusMix({ breakdown }: { breakdown: Record<string, number> }) {
  const parts = INTEGRITY_STATUSES.map((s) => ({ key: s, label: INTEGRITY_META[s].label, value: breakdown?.[s] ?? 0, hex: INTEGRITY_META[s].hex }));
  const total = parts.reduce((s, p) => s + p.value, 0);
  const r = 58, circ = 2 * Math.PI * r, gap = parts.filter((p) => p.value).length > 1 ? 4 : 0;
  let off = 0;
  return (
    <Panel i={5} title="Integrity status" subtitle="Attempts in the period, by current status">
      <div className="relative mx-auto grid h-[156px] w-[156px] place-items-center">
        <svg viewBox="0 0 140 140" className="absolute inset-0 h-full w-full -rotate-90" aria-hidden>
          <circle cx="70" cy="70" r={r} fill="none" stroke="var(--line)" strokeWidth="13" />
          {total > 0 && parts.filter((p) => p.value > 0).map((p, i) => {
            const len = (p.value / total) * circ;
            const el = <circle key={p.key} cx="70" cy="70" r={r} fill="none" stroke={p.hex} strokeWidth="13" strokeLinecap="round"
              strokeDasharray={`${Math.max(0.1, len - gap)} ${circ}`} strokeDashoffset={-off}
              style={{ animation: `donut-in 1.1s cubic-bezier(.16,1,.3,1) ${0.3 + i * 0.15}s both`, ["--C" as any]: circ }} />;
            off += len;
            return el;
          })}
        </svg>
        <div className="text-center">
          <div className="figure text-[28px] font-semibold leading-none text-slate-900"><CountUp value={total} /></div>
          <div className="mt-1 text-[11px] font-medium uppercase tracking-wide text-slate-400">attempts</div>
        </div>
      </div>
      <ul className="mt-5 space-y-2" aria-label="Integrity status breakdown">
        {parts.map((p) => (
          <li key={p.key} className="flex items-center justify-between text-xs">
            <span className="flex items-center gap-2 text-slate-600"><span className="h-2 w-2 rounded-full" style={{ background: p.hex }} />{p.label}</span>
            <span className="figure font-semibold text-slate-900">{p.value.toLocaleString("en-IN")}</span>
          </li>
        ))}
      </ul>
      {!total && <p className="mt-3 text-center text-xs text-slate-500"><Activity className="mr-1 inline h-3 w-3" />No attempts in this period</p>}
    </Panel>
  );
}
