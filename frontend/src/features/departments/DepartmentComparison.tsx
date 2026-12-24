/** Department intelligence (spec §21): fair comparison of departments for a period. */
import { useState } from "react";
import { BarList } from "@/components/charts";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Building2, CheckCircle2, Info } from "lucide-react";
import { Badge, Card, CardHeader, EmptyState, ErrorBox, Field, Input, Loading, PageHeader, Table, TBody, Td, Th, THead } from "@/components/ui";
import { get, qs } from "@/services/api-client";
import { cn, localInputToIso } from "@/utils";
import { todayIso } from "@/components/shared/assessment";
import { num } from "@/components/shared/performance";
import { TrendChart } from "@/features/departments/DepartmentInsights";

const pctText = (v?: number | null) => (v == null ? "—" : `${num(v, 1)}%`);

function Delta({ v }: { v?: number | null }) {
  if (v == null) return <span className="text-slate-400">—</span>;
  return <span className={cn("tabular-nums", v > 0 ? "text-emerald-700" : v < 0 ? "text-red-700" : "text-slate-600")}>{v > 0 ? "+" : ""}{num(v, 1)}</span>;
}

export default function DepartmentComparison() {
  const [start, setStart] = useState(todayIso(-90));
  const [end, setEnd] = useState(todayIso());
  const [selected, setSelected] = useState<number | null | undefined>(undefined);  // null is a real choice: people without a department
  const params = { start: start ? localInputToIso(`${start}T00:00`) : "", end: end ? localInputToIso(`${end}T23:59`) : "" };
  const q = useQuery({ queryKey: ["department-comparison", params], queryFn: () => get<any>(`/dashboard/departments/comparison${qs(params)}`) });
  const d = q.data;
  const depts: any[] = d?.departments ?? [];
  const current = depts.find((x) => x.department_id === selected) ?? depts[0];

  return (
    <div>
      <PageHeader title="Department Intelligence"
        description="Compare departments fairly: participation, difficulty-adjusted assessment scores, monthly ratings, skill strengths and gaps, trends and training needs." />
      <Card className="mb-4 flex flex-wrap items-end gap-3 p-4">
        <Field label="From"><Input type="date" value={start} onChange={(e) => setStart(e.target.value)} /></Field>
        <Field label="To"><Input type="date" value={end} onChange={(e) => setEnd(e.target.value)} /></Field>
        {d?.organization && (
          <div className="ml-auto text-xs text-slate-500">
            Organization success ratio {pctText(d.organization.success_ratio_pct)}
            {Object.keys(d.organization.by_difficulty_pct ?? {}).length > 0 && <> · {Object.entries(d.organization.by_difficulty_pct).map(([k, v]) => `${k} ${pctText(v as number)}`).join(" · ")}</>}
          </div>
        )}
      </Card>

      {q.isLoading ? <Loading /> : q.error ? <ErrorBox error={q.error} /> : !depts.length ? (
        <Card><EmptyState icon={<Building2 />} title="No departments in your scope" /></Card>
      ) : (
        <>
          <Card className="mb-4">
            <CardHeader title="Comparison" description="Select a row to see its trend, skills and training requirements." />
            <Table>
              <THead>
                <Th>Department</Th><Th className="text-right">Employees</Th><Th className="text-right">Participation</Th>
                <Th className="text-right">Raw assessment avg</Th><Th className="text-right">Difficulty-adjusted</Th>
                <Th className="text-right">Avg monthly rating</Th><Th className="text-right">Score change</Th>
                <Th className="text-right">Pending assessments</Th><Th className="text-right">Plans to approve</Th>
              </THead>
              <TBody>
                {depts.map((x) => (
                  <tr key={x.department_id ?? "none"} onClick={() => setSelected(x.department_id)}
                    className={cn("cursor-pointer", current?.department_id === x.department_id && "bg-accent-50/40 shadow-[inset_3px_0_0_0_#3157e0]")}>
                    <Td className="font-medium text-slate-900">
                      {x.department_id ? <Link to={`/admin/departments/${x.department_id}`} onClick={(e) => e.stopPropagation()} className="hover:text-accent-700 hover:underline">{x.department}</Link> : x.department}
                    </Td>
                    <Td className="text-right tabular-nums">{x.employees}</Td>
                    <Td className="text-right tabular-nums">{pctText(x.participation_pct)}</Td>
                    <Td className="text-right tabular-nums">{pctText(x.average_assessment_pct)}</Td>
                    <Td className="text-right tabular-nums font-medium">{pctText(x.adjusted_pct)}</Td>
                    <Td className="text-right tabular-nums">{x.average_monthly_rating != null ? num(x.average_monthly_rating, 2) : "—"}</Td>
                    <Td className="text-right"><Delta v={x.score_change} /></Td>
                    <Td className="text-right tabular-nums">{x.pending_assessments}</Td>
                    <Td className="text-right tabular-nums">{x.plans_awaiting_approval}</Td>
                  </tr>
                ))}
              </TBody>
            </Table>
            <div className="flex gap-2 border-t border-slate-100 px-5 py-3 text-xs text-slate-500">
              <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" /><span><span className="font-medium text-slate-700">How the adjusted score works.</span> {d.method}</span>
            </div>
          </Card>

          {current && (
            <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
              <Card>
                <CardHeader title={`${current.department}: average monthly score`} description="Approved reviews, last six months" />
                <TrendChart data={current.improvement_trend} y="average_score" domain={[0, 100]} label="Average score" />
              </Card>
              <Card>
                <CardHeader title="Strongest and weakest skills" description="Average attainment of the required level" />
                <div className="grid grid-cols-1 gap-5 p-5 text-sm sm:grid-cols-2">
                  <div>
                    <div className="mb-2 text-xs font-medium text-emerald-700">Strongest</div>
                    {current.strongest_skills.length
                      ? <BarList max={100} format={(v) => `${num(v, 0)}%`} items={current.strongest_skills.map((s: any) => ({ label: s.skill, value: s.attainment_pct ?? 0, tone: "good" as const }))} />
                      : <span className="text-slate-400">—</span>}
                  </div>
                  <div>
                    <div className="mb-2 text-xs font-medium text-amber-700">Weakest</div>
                    {current.weakest_skills.length
                      ? <BarList max={100} format={(v) => `${num(v, 0)}%`} items={current.weakest_skills.map((s: any) => ({ label: s.skill, value: s.attainment_pct ?? 0, tone: "warn" as const }))} />
                      : <span className="text-slate-400">—</span>}
                  </div>
                </div>
                <div className="border-t border-slate-100 px-5 py-3">
                  <div className="mb-1.5 text-xs font-medium text-slate-500">Skill-gap distribution (employee-skill pairs)</div>
                  <div className="flex flex-wrap gap-2">
                    {current.skill_gap_distribution.map((g: any) => (
                      <Badge key={g.gap} tone={g.gap === "0" ? "green" : g.gap === "1" ? "amber" : "red"}>{g.gap === "0" ? "No gap" : `Gap ${g.gap}`}: {g.count}</Badge>
                    ))}
                  </div>
                  {Object.keys(current.difficulty_mix ?? {}).length > 0 && (
                    <div className="mt-3 text-xs text-slate-500">Difficulty mix sat: {Object.entries(current.difficulty_mix).map(([k, v]) => `${k} ${num(v as number, 0)}%`).join(" · ")}</div>
                  )}
                </div>
              </Card>
              <Card>
                <CardHeader title="Training requirements" description="Skills with the most employees below the required level" />
                {!current.training_requirements.length ? <EmptyState icon={<CheckCircle2 />} title="No training needs" description="Everyone meets the required levels." /> : (
                  <div className="px-5 py-4">
                    <BarList format={(v) => `${v} employee(s)`}
                      items={current.training_requirements.map((t: any) => ({ label: t.skill, value: t.employees_below_required, tone: "warn" as const }))} />
                  </div>
                )}
                <p className="border-t border-slate-100 px-5 py-2.5 text-xs text-slate-500">{current.open_development_activities} open development activities.</p>
              </Card>
            </div>
          )}
        </>
      )}
    </div>
  );
}
