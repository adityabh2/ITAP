import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Briefcase, History, ListChecks, Plus, Users } from "lucide-react";
import {
  Badge, Button, Card, CardHeader, EmptyState, ErrorBox, KeyValue, LevelPips, Loading, PageHeader, StatusBadge, Table, TBody, Td, Th, THead,
} from "@/components/ui";
import { del, get, put } from "@/services/api-client";
import { AddSkillsDialog } from "@/features/skills/AddSkills";
import { useAuth } from "@/contexts/AuthContext";
import { useAction, useEmployeeOptions, useSkills } from "@/hooks/useApi";
import { fmtDateTime, titleCase } from "@/utils";
import { CompetencyEditor, InlineError, JsonBlock, useLevelNames, validateCompetencies, type CompRow } from "@/components/shared/organization";
import { DepartmentDialog } from "@/features/departments/DepartmentDialog";
import { DepartmentInsights } from "@/features/departments/DepartmentInsights";

export default function DepartmentDetail() {
  const { id } = useParams();
  const { can } = useAuth();
  const [editOpen, setEditOpen] = useState(false);
  const q = useQuery({ queryKey: ["department", id], queryFn: () => get(`/departments/${id}`) });
  const d = q.data;

  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  if (!d) return null;

  return (
    <div>
      <Link to="/admin/departments" className="mb-3 inline-flex items-center gap-1 text-xs text-slate-500 hover:text-slate-800">
        <ArrowLeft className="h-3.5 w-3.5" /> Departments
      </Link>
      <PageHeader title={d.name} description={d.description || undefined}
        actions={<>
          <StatusBadge status={d.is_active ? "active" : "inactive"} />
          {can("departments.manage") && <Button variant="secondary" onClick={() => setEditOpen(true)}>Edit department</Button>}
        </>} />

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader title="Details" />
          <div className="p-5">
            <KeyValue items={[
              ["Head", d.head_name], ["Manager", d.manager_name], ["Active members", d.member_count],
              ["Work categories", d.work_categories?.length ? <div className="flex flex-wrap gap-1">{d.work_categories.map((c: string) => <Badge key={c}>{c}</Badge>)}</div> : null],
              ["Assessment categories", d.assessment_categories?.length ? <div className="flex flex-wrap gap-1">{d.assessment_categories.map((c: string) => <Badge key={c} tone="teal">{c}</Badge>)}</div> : null],
              ["Targets", d.targets ? <span className="whitespace-pre-wrap">{d.targets}</span> : null],
            ]} />
          </div>
        </Card>
        <Card>
          <CardHeader title="Designations" description="Roles available in this department" />
          {d.designations?.length ? (
            <ul className="divide-y divide-slate-100">
              {d.designations.map((x: any) => <li key={x.id} className="px-5 py-2 text-sm text-slate-700">{x.name}</li>)}
            </ul>
          ) : <EmptyState icon={<Briefcase />} title="No designations linked" description={<>Link designations from the <Link className="text-accent-700 hover:underline" to="/admin/designations">Designations</Link> page.</>} />}
        </Card>
      </div>

      {can("employees.view") && <DepartmentInsights deptId={Number(id)} />}

      <Card className="mt-5">
        <CardHeader title="Members" description={`${d.members?.length ?? 0} people placed in this department`} />
        {d.members?.length ? (
          <Table>
            <THead><Th>Name</Th><Th>Employee ID</Th><Th>Email</Th><Th>Designation</Th><Th>Status</Th></THead>
            <TBody>
              {d.members.map((m: any) => (
                <tr key={m.id}>
                  <Td><Link to={`/admin/employees/${m.id}`} className="font-medium text-slate-900 hover:text-accent-700">{m.full_name}</Link></Td>
                  <Td>{m.employee_code ?? "—"}</Td>
                  <Td>{m.email}</Td>
                  <Td>{m.designation ?? "—"}</Td>
                  <Td><StatusBadge status={m.status} /></Td>
                </tr>
              ))}
            </TBody>
          </Table>
        ) : <EmptyState icon={<Users />} title="No members" description="Assign employees to this department from their profile." />}
      </Card>

      <CompetencyCard deptId={Number(id)} competencies={d.competencies ?? []} editable={can("skills.manage")} />
      <HistoryCard history={d.history ?? []} />

      <DepartmentDialog open={editOpen} onOpenChange={setEditOpen} dept={d} />
    </div>
  );
}

function CompetencyCard({ deptId, competencies, editable }: { deptId: number; competencies: any[]; editable: boolean }) {
  const skills = useSkills();
  const level = useLevelNames();
  const [editing, setEditing] = useState(false);
  const [rows, setRows] = useState<CompRow[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const inv = [["department", String(deptId)], ["departments"], ["skills"]];
  const remove = useAction((skillId: number) => del(`/departments/${deptId}/skills/${skillId}`), {
    success: "Skill no longer required here (it stays in the catalogue)", invalidate: inv });
  useEffect(() => {
    setRows(competencies.map((c) => ({ skill_id: c.skill_id, required_level: c.required_level, weight: c.weight })));
  }, [competencies, editing]);
  const save = useAction((b: any) => put(`/departments/${deptId}/competencies`, b), {
    success: "Competencies saved", invalidate: [["department", String(deptId)], ["skills"]], onSuccess: () => setEditing(false),
  });
  const submit = () => {
    const e = validateCompetencies(rows);
    setErr(e);
    if (!e) save.mutate(rows.map((r) => ({ skill_id: r.skill_id, required_level: r.required_level, weight: r.weight })));
  };
  return (
    <Card className="mt-5">
      <CardHeader title="Required skills" description="Skill levels expected of everyone in this department (designation requirements take precedence)."
        actions={editable && !editing && <>
          {competencies.length > 0 && <Button variant="secondary" size="sm" onClick={() => setEditing(true)}>Edit levels</Button>}
          <Button size="sm" onClick={() => setAdding(true)}><Plus className="h-3.5 w-3.5" /> Add skills</Button>
        </>} />
      <AddSkillsDialog kind="department" ownerId={deptId} existingIds={competencies.map((c) => c.skill_id)} open={adding}
        onClose={() => setAdding(false)} invalidate={inv} />
      {editing ? (
        <div className="p-5">
          <CompetencyEditor rows={rows} onChange={setRows} skills={skills.data ?? []} />
          {err && <InlineError error={err} />}
          <InlineError error={save.error} />
          <div className="mt-4 flex justify-end gap-2">
            <Button variant="secondary" onClick={() => { setEditing(false); setErr(null); }}>Cancel</Button>
            <Button onClick={submit} loading={save.isPending}>Save competencies</Button>
          </div>
        </div>
      ) : competencies.length ? (
        <Table>
          <THead><Th>Skill</Th><Th>Required level</Th><Th className="text-right">Weight</Th><Th /></THead>
          <TBody>
            {competencies.map((c) => (
              <tr key={c.skill_id}>
                <Td className="font-medium text-slate-900">{c.skill}</Td>
                <Td><div className="flex items-center gap-2"><LevelPips value={c.required_level} /><span className="text-xs text-slate-500">{c.required_level} · {level(c.required_level)}</span></div></Td>
                <Td className="text-right tabular-nums">{c.weight}</Td>
                <Td className="text-right">{editable && <Button size="sm" variant="ghost" loading={remove.isPending && remove.variables === c.skill_id}
                  onClick={() => remove.mutate(c.skill_id)} aria-label={`Stop requiring ${c.skill}`}>Remove</Button>}</Td>
              </tr>
            ))}
          </TBody>
        </Table>
      ) : <EmptyState icon={<ListChecks />} title="No skills required yet" description="Add the skills everyone in this department needs. They are used for skill gaps and for personal examination papers."
        action={editable ? <Button onClick={() => setAdding(true)}><Plus className="h-4 w-4" /> Add skills</Button> : undefined} />}
    </Card>
  );
}

function HistoryCard({ history }: { history: any[] }) {
  const people = useEmployeeOptions();
  const name = (id?: number | null) => (id ? people.data?.find((p) => p.id === id)?.full_name ?? `User #${id}` : "System");
  return (
    <Card className="mt-5">
      <CardHeader title="History" description="Most recent 100 changes" />
      {history.length ? (
        <ol className="relative space-y-4 px-5 py-4">
          {history.map((h) => (
            <li key={h.id} className="relative border-l-2 border-slate-200 pl-4">
              <span className="absolute -left-[5px] top-1.5 h-2 w-2 rounded-full bg-accent-600" />
              <div className="flex flex-wrap items-baseline gap-x-2 text-sm">
                <span className="font-medium text-slate-900">{titleCase(h.action)}</span>
                <span className="text-xs text-slate-500">by {name(h.actor_id)} · {fmtDateTime(h.at)}</span>
              </div>
              {h.details && Object.keys(h.details).length > 0 && (
                <details className="mt-1">
                  <summary className="cursor-pointer text-xs text-slate-500 hover:text-slate-700">Details</summary>
                  <div className="mt-1"><JsonBlock value={h.details} /></div>
                </details>
              )}
            </li>
          ))}
        </ol>
      ) : <EmptyState icon={<History />} title="No history recorded" />}
    </Card>
  );
}
