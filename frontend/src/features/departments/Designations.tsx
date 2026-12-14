import { AddSkillsDialog } from "@/features/skills/AddSkills";
import { useEffect, useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Briefcase, Plus, SearchX } from "lucide-react";
import {
  Badge, Button, Card, Checkbox, ConfirmButton, DataPagination, Dialog, DialogClose, EmptyState, ErrorBox, Field, Input, Loading, MoreOptions, PageHeader, Select, StatusBadge, TBody, THead, Table, Td, Textarea, Th,
} from "@/components/ui";
import { isDirty } from "@/hooks/useUnsavedGuard";
import { get, post, put, qs } from "@/services/api-client";
import { useListParams, useSearchParam } from "@/hooks/useListParams";
import { clearFilters, hasFilters, SortTh, type Page } from "@/features/organization/listing";
import { useAuth } from "@/contexts/AuthContext";
import { useAction, useDepartments, useSkills } from "@/hooks/useApi";
import { CompetencyEditor, InlineError, joinTags, splitLines, splitTags, validateCompetencies, type CompRow } from "@/components/shared/organization";

export default function Designations() {
  const { can } = useAuth();
  const manage = can("designations.manage");
  const lp = useListParams();
  const [search, setSearch] = useSearchParam(lp);
  const [editing, setEditing] = useState<any | null>(null);
  const [open, setOpen] = useState(false);
  const [compFor, setCompFor] = useState<any | null>(null);
  const depts = useDepartments(true);
  const q = useQuery({
    queryKey: ["designations", "list", lp.query],
    queryFn: () => get<Page<any>>(`/designations${qs({ status: "active", ...lp.query })}`),
    placeholderData: keepPreviousData,
  });
  const FILTERS = ["q", "status", "department_id"];
  const filtered = hasFilters(lp, FILTERS);
  const rows = q.data?.items ?? [];
  const deptName = (id: number) => depts.data?.find((d) => d.id === id)?.name ?? `#${id}`;
  const toggle = useAction(({ id, action }: { id: number; action: string }) => post(`/designations/${id}/${action}`), {
    success: (r: any) => (r.is_active ? "Designation activated" : "Designation deactivated"), invalidate: [["designations"]],
  });

  return (
    <div>
      <PageHeader title="Designations" description="Job titles, their responsibilities, the departments they belong to and required competencies."
        actions={manage && <Button onClick={() => { setEditing(null); setOpen(true); }}><Plus className="h-4 w-4" /> New designation</Button>} />
      <Card>
        <div className="grid grid-cols-1 gap-3 border-b border-slate-100 px-4 py-3 sm:grid-cols-2 lg:grid-cols-4">
          <Field label="Search" className="lg:col-span-2">
            <Input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search by name" aria-label="Search designations" />
          </Field>
          <Field label="Status">
            <Select value={lp.get("status", "active")} onChange={(e) => lp.set({ status: e.target.value === "active" ? "" : e.target.value })}>
              <option value="active">Active</option>
              <option value="inactive">Inactive</option>
              <option value="all">All</option>
            </Select>
          </Field>
          <Field label="Department">
            <Select value={lp.get("department_id")} onChange={(e) => lp.set({ department_id: e.target.value })}>
              <option value="">All departments</option>
              {depts.data?.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
            </Select>
          </Field>
        </div>
        {q.isLoading ? <Loading /> : q.error ? <div className="p-4"><ErrorBox error={q.error} /></div> : !rows.length ? (
          filtered ? (
            <EmptyState icon={<SearchX />} title="No designations match these filters" description="Try clearing a filter."
              action={<Button variant="secondary" onClick={() => { setSearch(""); clearFilters(lp, FILTERS); }}>Clear filters</Button>} />
          ) : (
            <EmptyState icon={<Briefcase />} title="No designations yet" description="Designations define what each role is responsible for and the skills it requires."
              action={manage && <Button onClick={() => { setEditing(null); setOpen(true); }}>New designation</Button>} />
          )
        ) : (
          <Table>
            <THead><SortTh lp={lp} k="name" defaultSort="name">Name</SortTh><Th>Departments</Th><Th>Responsibilities</Th><Th className="text-right">Competencies</Th>
              <SortTh lp={lp} k="employees" defaultSort="name" defaultDesc className="text-right">Employees</SortTh><Th>Status</Th><Th /></THead>
            <TBody>
              {rows.map((d) => (
                <tr key={d.id} className="hover:bg-slate-50/60">
                  <Td>
                    <div className="font-medium text-slate-900">{d.name}</div>
                    {d.description && <div className="max-w-xs truncate text-xs text-slate-500">{d.description}</div>}
                  </Td>
                  <Td>
                    <div className="flex max-w-xs flex-wrap gap-1">
                      {d.department_ids?.length ? d.department_ids.map((id: number) => <Badge key={id}>{deptName(id)}</Badge>) : <span className="text-slate-400">—</span>}
                    </div>
                  </Td>
                  <Td className="max-w-xs text-xs text-slate-600">
                    {d.responsibilities?.length ? <>{d.responsibilities.slice(0, 2).join("; ")}{d.responsibilities.length > 2 && ` +${d.responsibilities.length - 2} more`}</> : "—"}
                  </Td>
                  <Td className="text-right tabular-nums">{d.competencies?.length ?? 0}</Td>
                  <Td className="text-right tabular-nums">{d.employee_count}</Td>
                  <Td><StatusBadge status={d.is_active ? "active" : "inactive"} /></Td>
                  <Td className="whitespace-nowrap">
                    <div className="flex justify-end gap-1.5">
                      {can("skills.manage") && <Button size="sm" variant="ghost" onClick={() => setCompFor(d)}>Competencies</Button>}
                      {manage && <Button size="sm" variant="ghost" onClick={() => { setEditing(d); setOpen(true); }}>Edit</Button>}
                      {manage && (d.is_active ? (
                        <ConfirmButton title={`Deactivate ${d.name}?`} variant="danger" confirmLabel="Deactivate"
                          message={`It will no longer be offered when placing employees. ${d.employee_count} employee(s) currently hold it and keep it.`}
                          onConfirm={() => toggle.mutateAsync({ id: d.id, action: "deactivate" })}>Deactivate</ConfirmButton>
                      ) : (
                        <ConfirmButton title={`Activate ${d.name}?`} confirmLabel="Activate" message="It will be available again for placements."
                          onConfirm={() => toggle.mutateAsync({ id: d.id, action: "activate" })}>Activate</ConfirmButton>
                      ))}
                    </div>
                  </Td>
                </tr>
              ))}
            </TBody>
          </Table>
        )}
        {!!q.data && <DataPagination {...lp.pager(q.data.total)} noun="designations" />}
      </Card>
      <DesignationDialog open={open} onOpenChange={setOpen} desig={editing} departments={depts.data ?? []} />
      <CompetencyDialog desig={compFor} onClose={() => setCompFor(null)} />
    </div>
  );
}

const blank = { name: "", description: "", responsibilities: "", assessment_categories: "", evaluation_criteria: "", department_ids: [] as number[] };

function DesignationDialog({ open, onOpenChange, desig, departments }: { open: boolean; onOpenChange: (o: boolean) => void; desig: any | null; departments: any[] }) {
  const [f, setF] = useState(blank);
  const [base, setBase] = useState(blank);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    if (!open) return;
    setErr(null);
    const init = desig ? {
      name: desig.name, description: desig.description ?? "", responsibilities: (desig.responsibilities ?? []).join("\n"),
      assessment_categories: joinTags(desig.assessment_categories), evaluation_criteria: desig.evaluation_criteria ?? "",
      department_ids: desig.department_ids ?? [],
    } : blank;
    setF(init);
    setBase(init);
  }, [open, desig]);
  const set = (p: Partial<typeof blank>) => setF((x) => ({ ...x, ...p }));
  const save = useAction((b: any) => (desig ? put(`/designations/${desig.id}`, b) : post("/designations", b)), {
    success: desig ? "Designation updated" : "Designation created", invalidate: [["designations"], ["department"]], onSuccess: () => { setBase(f); onOpenChange(false); },
  });
  const submit = () => {
    if (!f.name.trim()) { setErr("Name is required"); document.getElementById("desig-name")?.focus(); return; }
    setErr(null);
    save.mutate({
      name: f.name.trim(), description: f.description.trim() || null, responsibilities: splitLines(f.responsibilities),
      assessment_categories: splitTags(f.assessment_categories), evaluation_criteria: f.evaluation_criteria.trim() || null,
      department_ids: f.department_ids,
    });
  };
  const toggleDept = (id: number, on: boolean) => set({ department_ids: on ? [...f.department_ids, id] : f.department_ids.filter((x) => x !== id) });

  return (
    <Dialog open={open} onOpenChange={onOpenChange} title={desig ? `Edit ${desig.name}` : "New designation"} wide dirty={isDirty(base, f)}
      footer={<><DialogClose asChild><Button variant="secondary">Cancel</Button></DialogClose><Button onClick={submit} loading={save.isPending}>Save</Button></>}>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <Field label="Name" error={err ?? undefined} className="sm:col-span-2"><Input id="desig-name" value={f.name} onChange={(e) => { set({ name: e.target.value }); if (err) setErr(null); }}
          onBlur={() => !f.name.trim() && setErr("Name is required")} autoFocus /></Field>
        <Field label="Departments" className="sm:col-span-2" hint="The departments in which this designation can be held">
          {departments.length ? (
            <div className="grid max-h-40 grid-cols-1 gap-1.5 overflow-y-auto rounded-md border border-slate-200 p-3 sm:grid-cols-2">
              {departments.map((d) => (
                <Checkbox key={d.id} label={<>{d.name}{!d.is_active && <span className="text-xs text-slate-400"> (inactive)</span>}</>}
                  checked={f.department_ids.includes(d.id)} onChange={(v) => toggleDept(d.id, v)} />
              ))}
            </div>
          ) : <p className="text-sm text-slate-500">No departments exist yet.</p>}
        </Field>
      </div>
      <MoreOptions label="More details" open={!!(f.description || f.assessment_categories || f.responsibilities || f.evaluation_criteria) || undefined}>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <Field label="Description" className="sm:col-span-2"><Textarea value={f.description} onChange={(e) => set({ description: e.target.value })} /></Field>
          <Field label="Assessment categories" hint="Comma-separated" className="sm:col-span-2"><Input value={f.assessment_categories} onChange={(e) => set({ assessment_categories: e.target.value })} /></Field>
          <Field label="Responsibilities" hint="One per line"><Textarea rows={5} value={f.responsibilities} onChange={(e) => set({ responsibilities: e.target.value })} /></Field>
          <Field label="Evaluation criteria" hint="How performance in this role is judged"><Textarea rows={5} value={f.evaluation_criteria} onChange={(e) => set({ evaluation_criteria: e.target.value })} /></Field>
        </div>
      </MoreOptions>
    </Dialog>
  );
}

function CompetencyDialog({ desig, onClose }: { desig: any | null; onClose: () => void }) {
  const skills = useSkills();
  const [rows, setRows] = useState<CompRow[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  useEffect(() => {
    setErr(null);
    setRows((desig?.competencies ?? []).map((c: any) => ({ skill_id: c.skill_id, required_level: c.required_level, weight: c.weight })));
  }, [desig]);
  const save = useAction((b: any) => put(`/designations/${desig?.id}/competencies`, b), {
    success: "Competencies saved", invalidate: [["designations"], ["skills"]], onSuccess: onClose,
  });
  const submit = () => {
    const e = validateCompetencies(rows);
    setErr(e);
    if (!e) save.mutate(rows.map((r) => ({ skill_id: r.skill_id, required_level: r.required_level, weight: r.weight })));
  };
  return (
    <Dialog open={!!desig} onOpenChange={(o) => !o && onClose()} title={`Competencies · ${desig?.name ?? ""}`} wide
      description="Designation requirements override department requirements for the same skill."
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button onClick={submit} loading={save.isPending}>Save competencies</Button></>}>
      <div className="mb-3 flex justify-end">
        <Button size="sm" onClick={() => setAdding(true)}>+ Add skills</Button>
      </div>
      <AddSkillsDialog kind="designation" ownerId={desig?.id} ownerName={desig?.name} existingIds={rows.map((r) => r.skill_id).filter((x): x is number => !!x)}
        open={adding} onClose={() => { setAdding(false); onClose(); }} invalidate={[["designations"]]} />
      <CompetencyEditor rows={rows} onChange={setRows} skills={skills.data ?? []} />
      {err && <InlineError error={err} />}
      <InlineError error={save.error} />
    </Dialog>
  );
}
