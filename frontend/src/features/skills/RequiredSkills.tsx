/**
 * Skills a department or a designation requires. One editor for both, used on Department Skills, Designation Skills
 * and the department page. Every change is saved at once; removing a requirement never touches the skill itself.
 */
import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { ListChecks, Plus, Search, X } from "lucide-react";
import { Badge, Button, Card, CardHeader, EmptyState, ErrorBox, Input, Loading, Select, Table, TBody, Td, Th, THead } from "@/components/ui";
import { del, get, patch } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { useAction } from "@/hooks/useApi";
import { cn } from "@/utils";
import { LevelSelect, useLevelNames } from "@/components/shared/organization";
import { AddSkillsDialog } from "./AddSkills";

export type RequiredSkill = { skill_id: number; skill: string; required_level: number; weight: number };
type Kind = "department" | "designation";
type Owner = { id: number; name: string; is_active: boolean; skill_count: number };

const WHO: Record<Kind, string> = {
  department: "Everyone in this department needs these skills. A designation can ask for more, or for a higher level.",
  designation: "Everyone with this designation needs these skills. They come before the department's for the same skill.",
};

export function RequiredSkillsCard({ kind, ownerId, ownerName, skills, className }: {
  kind: Kind; ownerId: number; ownerName?: string; skills: RequiredSkill[]; className?: string;
}) {
  const { can } = useAuth();
  const editable = can("skills.manage");
  const level = useLevelNames();
  const [adding, setAdding] = useState(false);
  const invalidate = [[`${kind}s`], [kind, String(ownerId)], ["skills"], ["structure"]];
  const path = (id: number) => `/${kind}s/${ownerId}/skills/${id}`;
  const change = useAction(({ id, ...body }: { id: number; required_level?: number; weight?: number }) => patch(path(id), body), { success: "Saved", invalidate });
  const remove = useAction((id: number) => del(path(id)), { success: "No longer required here. The skill stays in the catalogue.", invalidate });
  const add = <Button size="sm" onClick={() => setAdding(true)}><Plus className="h-3.5 w-3.5" /> Add skills</Button>;

  return (
    <Card className={className}>
      <CardHeader title={ownerName ? `Required skills: ${ownerName}` : "Required skills"} description={WHO[kind]} actions={editable && skills.length > 0 && add} />
      {!skills.length ? (
        <EmptyState icon={<ListChecks />} title="No skills required yet" description="Required skills decide which questions a person's examination takes, and show where people need training."
          action={editable ? add : undefined} />
      ) : (
        <Table>
          <THead><Th>Skill</Th><Th>Required level</Th><Th>Importance</Th>{editable && <Th><span className="sr-only">Remove</span></Th>}</THead>
          <TBody>
            {skills.map((s) => (
              <tr key={s.skill_id}>
                <Td className="font-medium text-slate-900">{s.skill}</Td>
                <Td>{editable ? <LevelSelect className="h-8 w-44" ariaLabel={`Required level of ${s.skill}`} value={s.required_level} onChange={(v) => v && change.mutate({ id: s.skill_id, required_level: v })} />
                  : `${s.required_level} · ${level(s.required_level)}`}</Td>
                <Td>{editable ? <Importance name={s.skill} value={s.weight} onChange={(weight) => change.mutate({ id: s.skill_id, weight })} /> : importanceLabel(s.weight)}</Td>
                {editable && <Td className="text-right"><Button size="icon" variant="ghost" aria-label={`Stop requiring ${s.skill}`} title="Stop requiring this skill"
                  loading={remove.isPending && remove.variables === s.skill_id} onClick={() => remove.mutate(s.skill_id)}><X className="h-4 w-4" /></Button></Td>}
              </tr>
            ))}
          </TBody>
        </Table>
      )}
      <AddSkillsDialog kind={kind} ownerId={ownerId} ownerName={ownerName} existingIds={skills.map((s) => s.skill_id)} open={adding} onClose={() => setAdding(false)} invalidate={invalidate} />
    </Card>
  );
}

const STEPS: [number, string][] = [[0.5, "Low"], [1, "Normal"], [2, "High"], [3, "Very high"]];
export const importanceLabel = (w: number) => STEPS.find(([v]) => v === w)?.[1] ?? `Custom (${w})`;

/** The stored weight, in words. A weight set earlier that is not one of the steps is kept and shown as custom. */
function Importance({ name, value, onChange }: { name: string; value: number; onChange: (w: number) => void }) {
  const known = STEPS.some(([v]) => v === value);
  return (
    <Select className="h-8 w-36" aria-label={`Importance of ${name}`} value={value} onChange={(e) => onChange(Number(e.target.value))}>
      {!known && <option value={value}>{importanceLabel(value)}</option>}
      {STEPS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
    </Select>
  );
}

function SkillsBy({ kind }: { kind: Kind }) {
  const [params, setParams] = useSearchParams();
  const [q, setQ] = useState("");
  const list = useQuery({ queryKey: [`${kind}s`, "required-skills"], queryFn: () => get<Owner[]>(`/${kind}s`) });
  const owners = useMemo(() => (list.data ?? []).filter((o) => o.is_active), [list.data]);
  const shown = owners.filter((o) => o.name.toLowerCase().includes(q.trim().toLowerCase()));
  const id = Number(params.get("id")) || owners[0]?.id;
  const chosen = owners.find((o) => o.id === id);
  const detail = useQuery({ queryKey: [kind, String(id), "required-skills"], enabled: !!id, queryFn: () => get<{ competencies: RequiredSkill[] }>(`/${kind}s/${id}/skills`) });
  const open = (to: number) => setParams({ id: String(to) }, { replace: true });
  const plural = `${kind}s`;

  if (list.isLoading) return <Loading />;
  if (list.error) return <ErrorBox error={list.error} onRetry={() => list.refetch()} />;
  if (!owners.length) return <Card><EmptyState icon={<ListChecks />} title={`No ${plural} yet`} description={`Add ${plural} first, then choose the skills each one needs.`} /></Card>;
  return (
    <div className="grid gap-5 lg:grid-cols-[280px_minmax(0,1fr)]">
      {/* On a phone the list is a select, so the skills are visible without scrolling past every name. */}
      <Select className="lg:hidden" aria-label={`Choose a ${kind}`} value={id} onChange={(e) => open(Number(e.target.value))}>
        {owners.map((o) => <option key={o.id} value={o.id}>{o.name} ({o.skill_count})</option>)}
      </Select>
      <Card className="hidden self-start p-3 lg:block">
        <div className="relative">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" aria-hidden />
          <Input className="pl-9" value={q} onChange={(e) => setQ(e.target.value)} placeholder={`Search ${plural}`} aria-label={`Search ${plural}`} />
        </div>
        <ul className="mt-2 max-h-[62vh] space-y-0.5 overflow-y-auto" aria-label={plural}>
          {shown.map((o) => (
            <li key={o.id}>
              <button type="button" onClick={() => open(o.id)} aria-current={o.id === id ? "true" : undefined}
                className={cn("flex w-full items-center gap-2 rounded-md px-3 py-2 text-left text-sm transition-colors", o.id === id ? "bg-accent-50 font-medium text-accent-800" : "text-slate-700 hover:bg-slate-50")}>
                <span className="min-w-0 flex-1 truncate">{o.name}</span>
                {o.skill_count ? <span className="text-xs tabular-nums text-slate-500" title={`${o.skill_count} required skills`}>{o.skill_count}</span> : <Badge tone="amber">None</Badge>}
              </button>
            </li>
          ))}
          {!shown.length && <li className="px-3 py-3 text-sm text-slate-500">Nothing matches “{q}”.</li>}
        </ul>
      </Card>
      {detail.error ? <ErrorBox error={detail.error} onRetry={() => detail.refetch()} /> : !detail.data || !chosen ? <Loading />
        : <RequiredSkillsCard key={chosen.id} kind={kind} ownerId={chosen.id} ownerName={chosen.name} skills={detail.data.competencies} className="self-start" />}
    </div>
  );
}

export const DepartmentSkills = () => <SkillsBy kind="department" />;
export const DesignationSkills = () => <SkillsBy kind="designation" />;
