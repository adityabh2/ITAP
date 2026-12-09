/**
 * Adaptive planning (spec §17): weak / strong areas from recent results and a recommended blueprint that keeps the
 * question count, difficulty mix and marks per paper equal for every employee. Nothing changes until an administrator
 * applies it, which saves the blueprint and (for a published assessment) publishes a new version.
 */
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, FileText } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { Badge, Card, CardHeader, ConfirmButton, EmptyState, ErrorBox, Field, Input, Loading, Select, TBody, Td, Th, THead, Table } from "@/components/ui";
import { get, post, qs } from "@/services/api-client";
import { useEmployeeOptions, useQuestionCategories, useSkills } from "@/hooks/useApi";
import { pct } from "@/utils";

function AreaTable({ title, rows }: { title: string; rows: any[] }) {
  return (
    <div>
      <div className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">{title}</div>
      {!rows.length ? <p className="text-xs text-slate-400">Nothing with enough evidence.</p> : (
        <Table className="rounded-md border border-slate-200">
          <THead><Th>Area</Th><Th>Score</Th><Th>Evidence</Th></THead>
          <TBody>
            {rows.map((r) => (
              <tr key={r.id}>
                <Td className="text-sm">{r.name}</Td>
                <Td className="tabular-nums">{pct(r.percentage)}</Td>
                <Td className="text-xs text-slate-500">{r.questions} questions · {r.attempts} attempts · {r.employees} people</Td>
              </tr>
            ))}
          </TBody>
        </Table>
      )}
    </div>
  );
}

export function AdaptivePlan({ a, canManage, dirty }: { a: any; canManage: boolean; dirty: boolean }) {
  const qc = useQueryClient();
  const emps = useEmployeeOptions();
  const skills = useSkills();
  const cats = useQuestionCategories();
  const [userId, setUserId] = useState("");
  const [maxShift, setMaxShift] = useState("3");
  const [lookback, setLookback] = useState("90");
  const params = { user_id: userId || undefined, max_shift: Number(maxShift) || 0, lookback_days: Number(lookback) || 90 };
  const plan = useQuery({
    queryKey: ["assessment", String(a.id), "adaptive", params],
    queryFn: () => get<any>(`/assessments/${a.id}/adaptive-plan${qs(params)}`),
    placeholderData: keepPreviousData,
  });
  // Everyone the assessment reaches (direct, department, designation and role targets), within the caller's scope.
  const targeted = new Set<number>(plan.data?.targeted_user_ids ?? a.targets?.user_ids ?? []);

  const ruleLabel = (r: any) => [
    r.scope === "own_modules" ? "Own modules" : null,
    r.skill_id ? (skills.data ?? []).find((s) => s.id === r.skill_id)?.name ?? `Skill #${r.skill_id}` : null,
    r.category_id ? (cats.data ?? []).find((c) => c.id === r.category_id)?.name ?? `Topic #${r.category_id}` : null,
    r.difficulty ?? "any difficulty",
  ].filter(Boolean).join(" · ");

  async function apply() {
    try {
      const r = await post<any>(`/assessments/${a.id}/adaptive-plan/apply`, {
        blueprint: plan.data.recommended_blueprint, based_on_blueprint: plan.data.current_blueprint,
      });
      toast.success(r.published ? `Applied and published as version ${r.assessment.published_version}` : "Applied to the draft");
      qc.invalidateQueries({ queryKey: ["assessment", String(a.id)] });
      qc.invalidateQueries({ queryKey: ["assessments"] });
    } catch (e) { toast.error((e as Error).message); }
  }

  const d = plan.data;
  const checks = d?.checks;
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader title="Adaptive planning" description="Uses evaluated results from the look-back window. Areas need at least 3 questions of evidence to count as weak (< 60%) or strong (≥ 80%)." />
        <div className="flex flex-wrap items-end gap-3 p-5">
          <Field label="Based on">
            <Select className="w-72" value={userId} onChange={(e) => setUserId(e.target.value)}>
              <option value="">All targeted employees</option>
              {(emps.data ?? []).filter((e) => !targeted.size || targeted.has(e.id)).map((e) => <option key={e.id} value={e.id}>{e.full_name}</option>)}
            </Select>
          </Field>
          <Field label="Move up to (questions)"><Input className="w-24" type="number" min={0} max={50} value={maxShift} onChange={(e) => setMaxShift(e.target.value)} /></Field>
          <Field label="Look back (days)"><Input className="w-24" type="number" min={1} max={730} value={lookback} onChange={(e) => setLookback(e.target.value)} /></Field>
        </div>
      </Card>

      {plan.isLoading ? <Loading /> : plan.error ? <ErrorBox error={plan.error} /> : d && (
        <>
          <Card>
            <CardHeader title="What the results show" description={`${d.profile.attempts} evaluated attempt(s) from ${d.employees_with_results} of ${d.employees_targeted} targeted employee(s).`} />
            <div className="grid grid-cols-1 gap-5 p-5 lg:grid-cols-2">
              <AreaTable title="Weak skills" rows={d.profile.skills.weak} />
              <AreaTable title="Strong skills" rows={d.profile.skills.strong} />
              <AreaTable title="Weak topics" rows={d.profile.topics.weak} />
              <AreaTable title="Weak modules" rows={d.profile.modules.weak} />
            </div>
          </Card>

          <Card>
            <CardHeader title="Recommended blueprint" description="Read-only until you apply it."
              actions={canManage && d.applicable && (
                <ConfirmButton size="md" variant="primary" title="Apply recommendation" confirmLabel="Apply"
                  message={<div className="space-y-2">
                    {dirty && <p className="text-amber-700">You have unsaved edits on this page; they are not included. Save or discard them first.</p>}
                    <p>The blueprint is replaced by the recommended one.{a.status === "published" ? " A new version is published; only future sessions that have not opened use it." : " The assessment is still a draft; publish it when ready."}</p>
                  </div>}
                  onConfirm={apply}>Apply</ConfirmButton>
              )} />
            <div className="space-y-4 p-5">
              {d.notes?.map((n: string, i: number) => <p key={i} className="text-sm text-slate-600">{n}</p>)}
              {!d.current_blueprint?.length ? <EmptyState icon={<FileText />} title="No blueprint" description="Adaptive planning adjusts blueprint rules; switch the question source to a blueprint first." /> : (
                <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
                  {(["current_blueprint", "recommended_blueprint"] as const).map((k) => (
                    <div key={k}>
                      <div className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">{k === "current_blueprint" ? "Current" : "Recommended"}</div>
                      <Table className="rounded-md border border-slate-200">
                        <THead><Th>Rule</Th><Th>Count</Th></THead>
                        <TBody>{d[k].map((r: any, i: number) => <tr key={i}><Td className="text-sm">{ruleLabel(r)}</Td><Td className="tabular-nums">{r.count}</Td></tr>)}</TBody>
                      </Table>
                    </div>
                  ))}
                </div>
              )}
              {d.shifts?.length > 0 && (
                <ul className="space-y-1 text-sm">
                  {d.shifts.map((s: any, i: number) => (
                    <li key={i} className="flex flex-wrap items-center gap-2 text-slate-700">
                      <span>{s.from}</span><ArrowRight className="h-3.5 w-3.5 text-slate-400" /><span className="font-medium">{s.to}</span>
                      <span className="text-xs text-slate-500">({s.reason})</span>
                    </li>
                  ))}
                </ul>
              )}
              {checks && (
                <div className="flex flex-wrap gap-2 text-xs">
                  <Badge tone={checks.total_questions.before === checks.total_questions.after ? "green" : "red"}>Questions {checks.total_questions.before} → {checks.total_questions.after}</Badge>
                  <Badge tone={JSON.stringify(checks.difficulty_mix.before) === JSON.stringify(checks.difficulty_mix.after) ? "green" : "red"}>
                    Difficulty mix {Object.entries(checks.difficulty_mix.after).map(([k, v]) => `${k} ${v}`).join(", ")}
                  </Badge>
                  <Badge tone={checks.marks_per_paper.before === checks.marks_per_paper.after ? "green" : "red"}>Marks per paper {checks.marks_per_paper.before ?? "varies"} → {checks.marks_per_paper.after ?? "varies"}</Badge>
                  <Badge tone={checks.pool.ok ? "green" : "red"}>{checks.pool.ok ? "Pool sufficient" : checks.pool.message ?? "Pool too small"}</Badge>
                </div>
              )}
            </div>
          </Card>
        </>
      )}
    </div>
  );
}
