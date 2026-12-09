import { useId } from "react";
import { chartMotion } from "@/styles/tokens";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Area, AreaChart, CartesianGrid, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { tooltipStyle } from "@/components/charts";
import { Card, CardHeader, DataPagination, EmptyState, ErrorBox, Loading, PageHeader, StatCard, StatGrid, StatusBadge, TBody, THead, Table, Td, Th } from "@/components/ui";
import { get, qs } from "@/services/api-client";
import { useListParams } from "@/hooks/useListParams";
import { cn, fmtDate, fmtDateTime, titleCase } from "@/utils";
import { ArrowRight, Award, CheckCircle2, ClipboardCheck, Gauge, XCircle } from "lucide-react";

type R = {
  attempt_id: number; assessment: string; kind: string; mode: string; attempt_number: number; submitted_at: string | null;
  submit_reason: string | null; status: string; display_status: string; percentage: number | null; score: number | null; raw_score?: number | null; credited_score?: number | null; max_score: number | null; passed: boolean | null;
};

/** Percentage with a slim bar and a pass/fail chip. */
function Score({ r }: { r: R }) {
  if (r.percentage == null) return <span className="text-slate-400">—</span>;
  const pct = Math.max(0, Math.min(100, r.percentage));
  return (
    <div className="ml-auto flex w-full max-w-[220px] flex-col items-end gap-1">
      <div className="flex items-center gap-2">
        <span className="figure text-sm font-semibold text-slate-900">{r.percentage.toFixed(1)}%</span>
        <span className={cn("inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-semibold",
          r.passed ? "bg-emerald-50 text-emerald-700" : "bg-red-50 text-red-700")}>
          {r.passed ? <CheckCircle2 className="h-3 w-3" /> : <XCircle className="h-3 w-3" />}{r.passed ? "Pass" : "Fail"}
        </span>
      </div>
      <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-100" aria-hidden>
        <div className="h-full origin-left animate-grow-x rounded-full" style={{ width: `${pct}%`, background: r.passed ? "linear-gradient(90deg,#34d399,#10b981)" : "linear-gradient(90deg,#fb7185,#f43f5e)" }} />
      </div>
      {r.raw_score != null && r.raw_score < 0 && <span className="text-[11px] text-slate-500">Raw {r.raw_score} · credited {r.credited_score}</span>}
    </div>
  );
}

export default function MyResults() {
  const gid = useId().replace(/:/g, "");
  const lp = useListParams();
  // Trend: the newest results (server-capped); the table below is paged on the server.
  const q = useQuery({ queryKey: ["my-results"], queryFn: () => get<R[]>("/my/results") });
  const page = useQuery({
    queryKey: ["my-results", "paged", lp.page, lp.pageSize],
    queryFn: () => get<{ items: R[]; total: number }>(`/my/results${qs({ page: lp.page, page_size: lp.pageSize })}`),
    placeholderData: keepPreviousData,
  });
  if (q.isLoading || page.isLoading) return <Loading />;
  if (q.error || page.error) return <ErrorBox error={q.error ?? page.error} />;
  const rows = page.data!.items;
  const trend = q.data!.filter((r) => r.percentage != null && r.submitted_at).slice().reverse()
    .map((r) => ({ date: fmtDate(r.submitted_at), pct: r.percentage, name: r.assessment }));

  const scored = q.data!.filter((r) => r.percentage != null);
  const avg = scored.length ? scored.reduce((s, r) => s + (r.percentage ?? 0), 0) / scored.length : null;
  const best = scored.length ? Math.max(...scored.map((r) => r.percentage ?? 0)) : null;
  const passed = scored.filter((r) => r.passed).length;

  return (
    <>
      <PageHeader title="My Results" description="Results appear according to each assessment's publication policy." />
      {scored.length > 0 && (
        <StatGrid className="mb-6">
          <StatCard icon={<ClipboardCheck />} label="Results released" value={scored.length} hint="Your most recent results" />
          <StatCard icon={<Gauge />} label="Average score" value={avg == null ? "—" : `${avg.toFixed(1)}%`} />
          <StatCard icon={<Award />} label="Best score" value={best == null ? "—" : `${best.toFixed(1)}%`} />
          <StatCard icon={<CheckCircle2 />} label="Passed" value={passed} hint={`${Math.round((passed / scored.length) * 100)}% pass rate`} />
        </StatGrid>
      )}
      {trend.length > 1 && (
        <Card className="mb-6">
          <CardHeader title="Score trend" description="Percentage per submitted attempt, oldest to newest" />
          <div className="h-60 px-3 py-4" role="img" aria-label="Score trend">
            <ResponsiveContainer>
              <AreaChart data={trend} margin={{ top: 8, right: 12, bottom: 0, left: -18 }}>
                <defs>
                  <linearGradient id={`st${gid}`} x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0" stopColor="#3157e0" stopOpacity={0.3} /><stop offset="1" stopColor="#3157e0" stopOpacity={0} />
                  </linearGradient>
                </defs>
                <CartesianGrid vertical={false} strokeDasharray="3 4" stroke="var(--grid)" />
                <XAxis dataKey="date" tick={{ fontSize: 11, fill: "var(--mut)" }} axisLine={false} tickLine={false} />
                <YAxis domain={[0, 100]} unit="%" tick={{ fontSize: 11, fill: "var(--mut)" }} axisLine={false} tickLine={false} width={48} />
                <Tooltip {...tooltipStyle} cursor={{ stroke: "#3157e0", strokeDasharray: "4 4", strokeOpacity: 0.5 }}
                  formatter={(v: number) => [`${v}%`, "Score"]} labelFormatter={(_, p) => p?.[0]?.payload?.name ?? ""} />
                {avg != null && <ReferenceLine y={Math.round(avg * 10) / 10} stroke="var(--mut)" strokeDasharray="4 4" strokeOpacity={0.6} />}
                <Area type="monotone" dataKey="pct" name="Score" stroke="#3157e0" strokeWidth={2.5} fill={`url(#st${gid})`}
                  dot={{ r: 3, fill: "var(--card-solid)", stroke: "#3157e0", strokeWidth: 2 }} activeDot={{ r: 5, strokeWidth: 2, stroke: "var(--card-solid)" }}
                  animationDuration={1200} {...chartMotion()} />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </Card>
      )}
      <Card>
        {rows.length === 0 ? <EmptyState icon={<ClipboardCheck />} title="No submitted assessments yet" description="Once you submit an exam, its result appears here when it is released." /> : (
          <Table>
            <THead><Th>Assessment</Th><Th>Submitted</Th><Th>How</Th><Th>Status</Th><Th className="text-right">Score</Th><Th /></THead>
            <TBody>
              {rows.map((r) => (
                <tr key={r.attempt_id}>
                  <Td><div className="font-medium text-slate-900">{r.assessment}</div><div className="text-xs text-slate-500">{titleCase(r.kind)} · attempt {r.attempt_number}</div></Td>
                  <Td>{fmtDateTime(r.submitted_at)}</Td>
                  <Td className="text-xs">{titleCase(r.submit_reason)}</Td>
                  <Td><StatusBadge status={r.status === "submitted" ? "submitted" : r.percentage == null ? "pending" : "evaluated"} label={r.display_status} /></Td>
                  <Td className="text-right"><Score r={r} /></Td>
                  <Td className="text-right">
                    <Link className="inline-flex items-center gap-1 text-xs font-medium text-accent-700 hover:underline" to={`/my/results/${r.attempt_id}`}>View <ArrowRight className="h-3 w-3" /></Link>
                  </Td>
                </tr>
              ))}
            </TBody>
          </Table>
        )}
        <DataPagination {...lp.pager(page.data!.total)} noun="results" />
      </Card>
    </>
  );
}
