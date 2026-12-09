/** Skill intelligence: the matrix with previous level, improvement, reassessment dates and recommended learning,
 *  strongest / weakest skills, and a per-skill history line chart. */
import { useQuery } from "@tanstack/react-query";
import { ArrowDownRight, ArrowUpRight, History, Minus } from "lucide-react";
import type { ReactNode } from "react";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Badge, Card, CardHeader, EmptyState, ErrorBox, LevelPips, Loading, Table, TBody, Td, Th, THead } from "@/components/ui";
import { tooltipStyle } from "@/components/charts";
import { fmtDate } from "@/utils";
import { chartMotion } from "@/styles/tokens";
import { skillsApi, type MatrixRow, type SkillSeries, type StrengthRow } from "@/features/skills/api";

function Improvement({ v }: { v: number | null }) {
  if (v == null) return <span className="text-slate-400">—</span>;
  const Icon = v > 0 ? ArrowUpRight : v < 0 ? ArrowDownRight : Minus;
  return <span className={`inline-flex items-center gap-0.5 tabular-nums ${v > 0 ? "text-emerald-700" : v < 0 ? "text-red-700" : "text-slate-600"}`}><Icon className="h-3.5 w-3.5" />{v > 0 ? "+" : ""}{v}%</span>;
}

export function SkillIntelligenceTable({ rows, renderAction }: { rows: MatrixRow[]; renderAction?: (r: MatrixRow) => ReactNode }) {
  return (
    <Table>
      <THead>
        <Th>Skill</Th><Th>Current vs required</Th><Th>Previous</Th><Th>Improvement</Th><Th>Last assessed</Th><Th>Next reassessment</Th>
        <Th>Recommended learning</Th>{renderAction && <Th />}
      </THead>
      <TBody>
        {rows.map((r) => (
          <tr key={r.skill_id}>
            <Td className="font-medium text-slate-900">
              {r.skill}
              <div className="text-[11px] font-normal text-slate-500">
                {r.required_source ? `Required by ${r.required_source}` : "Not required"}
                {r.target_proficiency ? ` · target ${r.target_proficiency}` : ""}{r.difficulty ? ` · ${r.difficulty}` : ""}
              </div>
            </Td>
            <Td>
              <div className="flex items-center gap-2">
                <LevelPips value={r.current_level} required={r.required_level} />
                <span className="whitespace-nowrap text-xs text-slate-500">{r.current_level ?? "–"} / {r.required_level ?? "n/a"}</span>
              </div>
              {r.gap > 0 && <div className="mt-0.5 text-[11px] text-amber-700">Gap {r.gap}</div>}
            </Td>
            <Td className="tabular-nums">{r.previous_level ?? <span className="text-slate-400">—</span>}</Td>
            <Td className="text-xs"><Improvement v={r.improvement_pct} /></Td>
            <Td className="whitespace-nowrap text-xs">{r.last_assessment_date ? fmtDate(r.last_assessment_date) : <span className="text-slate-400">Not yet</span>}</Td>
            <Td className="whitespace-nowrap text-xs">
              {r.next_reassessment_date
                ? <span className={r.reassessment_due ? "font-medium text-red-700" : ""}>{fmtDate(r.next_reassessment_date)}{r.reassessment_due ? " · due" : ""}</span>
                : <span className="text-slate-400">After first assessment</span>}
            </Td>
            <Td className="text-xs">
              {r.recommended_modules.length ? (
                <ul className="space-y-0.5">
                  {r.recommended_modules.map((m) => <li key={m.module_id}>{m.name}{m.assigned && <Badge tone="blue" className="ml-1">assigned</Badge>}</li>)}
                </ul>
              ) : <span className="text-slate-400">—</span>}
            </Td>
            {renderAction && <Td className="whitespace-nowrap text-right">{renderAction(r)}</Td>}
          </tr>
        ))}
      </TBody>
    </Table>
  );
}

function StrengthList({ title, rows, tone }: { title: string; rows: StrengthRow[]; tone: "good" | "warn" }) {
  return (
    <Card>
      <CardHeader title={title} />
      {!rows.length ? <p className="px-5 py-4 text-sm text-slate-400">Not enough rated skills yet.</p> : (
        <ul className="divide-y divide-slate-100">
          {rows.map((r) => (
            <li key={r.skill_id} className="flex items-center justify-between gap-3 px-5 py-2.5 text-sm">
              <span className="text-slate-800">{r.skill}</span>
              <span className="flex items-center gap-2">
                <LevelPips value={r.current_level} required={r.required_level} />
                <span className={`w-10 text-right text-xs tabular-nums ${tone === "good" ? "text-emerald-700" : "text-amber-700"}`}>{r.margin > 0 ? "+" : ""}{r.margin}</span>
              </span>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

export function StrengthsAndWeaknesses({ uid }: { uid: number }) {
  const q = useQuery({ queryKey: ["skill-history", uid], queryFn: () => skillsApi.history(uid) });
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  return (
    <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
      <StrengthList title="Strongest skills" rows={q.data!.strongest} tone="good" />
      <StrengthList title="Weakest skills" rows={q.data!.weakest} tone="warn" />
    </div>
  );
}

/** Official level (left axis, 1–5) and assessment scores (right axis, %) over time for one skill. */
export function SkillHistoryChart({ series, height = 240 }: { series: SkillSeries; height?: number }) {
  const data = series.points.map((p) => ({
    date: fmtDate(p.at), level: p.kind === "official" ? p.level : null, score: p.kind === "assessment" ? p.score : null,
  }));
  if (!data.length) return <EmptyState icon={<History />} title="No history yet" description="Official ratings and assessment results will appear here." />;
  return (
    <div style={{ height }} role="img" aria-label={`${series.skill} history: official level and assessment scores`}>
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={data} margin={{ top: 10, right: 8, bottom: 0, left: -14 }}>
          <CartesianGrid vertical={false} strokeDasharray="3 4" stroke="var(--grid)" />
          <XAxis dataKey="date" tick={{ fontSize: 11, fill: "var(--mut)" }} axisLine={false} tickLine={false} />
          <YAxis yAxisId="level" domain={[0, 5]} ticks={[1, 2, 3, 4, 5]} tick={{ fontSize: 11, fill: "var(--mut)" }} axisLine={false} tickLine={false} />
          <YAxis yAxisId="score" orientation="right" domain={[0, 100]} unit="%" tick={{ fontSize: 11, fill: "var(--mut)" }} axisLine={false} tickLine={false} />
          <Tooltip {...tooltipStyle} cursor={{ stroke: "var(--mut)", strokeDasharray: "4 4", strokeOpacity: 0.5 }} />
          <Legend iconType="circle" wrapperStyle={{ fontSize: 12, color: "var(--ink)" }} />
          <Line yAxisId="level" type="stepAfter" dataKey="level" name="Official level" stroke="#3157e0" strokeWidth={2.5} connectNulls dot={{ r: 3.5, fill: "var(--card-solid)", stroke: "#3157e0", strokeWidth: 2 }} activeDot={{ r: 5 }} animationDuration={1000} {...chartMotion()} />
          <Line yAxisId="score" type="linear" dataKey="score" name="Assessment score" stroke="#10b981" strokeWidth={2.5} connectNulls dot={{ r: 3.5, fill: "var(--card-solid)", stroke: "#10b981", strokeWidth: 2 }} activeDot={{ r: 5 }} animationDuration={1000} animationBegin={150} {...chartMotion()} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}
