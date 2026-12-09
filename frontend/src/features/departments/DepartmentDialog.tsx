import { useEffect, useState } from "react";
import { Button, Dialog, DialogClose, Field, Input, MoreOptions, SearchField, Textarea } from "@/components/ui";
import { isDirty } from "@/hooks/useUnsavedGuard";
import { post, put } from "@/services/api-client";
import { useAction, useDepartments, useEmployeeOptions } from "@/hooks/useApi";
import { buildDeptTree, descendantIds, flattenTree } from "@/features/setup/model";
import { joinTags, splitTags } from "@/components/shared/organization";

const blank = { name: "", code: "", parent_id: "", description: "", head_user_id: "", manager_user_id: "", work_categories: "", assessment_categories: "", targets: "" };

/** Create (dept = null) or edit a department. */
export function DepartmentDialog({ open, onOpenChange, dept }: { open: boolean; onOpenChange: (o: boolean) => void; dept: any | null }) {
  const people = useEmployeeOptions();
  const allDepts = useDepartments();
  const [f, setF] = useState(blank);
  const [base, setBase] = useState(blank);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    if (!open) return;
    setErr(null);
    const init = dept ? {
      name: dept.name ?? "", code: dept.code ?? "", parent_id: dept.parent_id ? String(dept.parent_id) : "", description: dept.description ?? "",
      head_user_id: dept.head_user_id ? String(dept.head_user_id) : "", manager_user_id: dept.manager_user_id ? String(dept.manager_user_id) : "",
      work_categories: joinTags(dept.work_categories), assessment_categories: joinTags(dept.assessment_categories), targets: dept.targets ?? "",
    } : blank;
    setF(init);
    setBase(init);
  }, [open, dept]);
  const set = (p: Partial<typeof blank>) => setF((x) => ({ ...x, ...p }));
  const save = useAction((b: any) => (dept ? put(`/departments/${dept.id}`, b) : post("/departments", b)), {
    success: dept ? "Department updated" : "Department created",
    invalidate: [["departments"], ["department"], ["setup-status"], ["org-structure"]],
    onSuccess: () => { setBase(f); onOpenChange(false); },
  });
  const submit = () => {
    if (!f.name.trim()) { setErr("Name is required"); document.getElementById("dept-name")?.focus(); return; }
    setErr(null);
    save.mutate({
      name: f.name.trim(), code: f.code.trim() || null, parent_id: f.parent_id ? Number(f.parent_id) : null, description: f.description.trim() || null,
      head_user_id: f.head_user_id ? Number(f.head_user_id) : null, manager_user_id: f.manager_user_id ? Number(f.manager_user_id) : null,
      work_categories: splitTags(f.work_categories), assessment_categories: splitTags(f.assessment_categories),
      targets: f.targets.trim() || null,
    });
  };
  const blocked = dept ? descendantIds(allDepts.data ?? [], dept.id) : new Set<number>();
  const parentOptions = flattenTree(buildDeptTree(allDepts.data ?? [])).filter((d) => !blocked.has(d.id));
  // Keep currently-assigned people selectable even if they fall outside the options list.
  const opts = people.data ?? [];
  const withCurrent = (id: string, nameHint?: string) =>
    id && !opts.some((p) => String(p.id) === id) ? [{ id: Number(id), full_name: nameHint ?? `#${id}`, email: "" }, ...opts] : opts;

  const num = (v: string) => (v ? Number(v) : null);
  const str = (v: number | null) => (v ? String(v) : "");
  const personOpts = (id: string, hint?: string) => withCurrent(id, hint).map((p) => ({ value: p.id, label: p.full_name, hint: p.email }));
  const extraFilled = !!(f.code || f.description || f.work_categories || f.assessment_categories || f.targets);

  return (
    <Dialog open={open} onOpenChange={onOpenChange} title={dept ? `Edit ${dept.name}` : "New department"} wide dirty={isDirty(base, f)}
      footer={<><DialogClose asChild><Button variant="secondary">Cancel</Button></DialogClose><Button onClick={submit} loading={save.isPending}>Save</Button></>}>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <Field label="Name" error={err ?? undefined} className="sm:col-span-2">
          <Input id="dept-name" value={f.name} onChange={(e) => { set({ name: e.target.value }); if (err) setErr(null); }}
            onBlur={() => !f.name.trim() && setErr("Name is required")} autoFocus />
        </Field>
        <SearchField label="Parent department" hint="A department cannot sit under itself or its sub-departments" emptyLabel="None (top level)"
          options={parentOptions.map((d) => ({ value: d.id, label: `${"  ".repeat(d.depth)}${d.name}` }))}
          value={num(f.parent_id)} onChange={(v) => set({ parent_id: str(v) })} />
        <SearchField label="Department head" options={personOpts(f.head_user_id, dept?.head_name)}
          value={num(f.head_user_id)} onChange={(v) => set({ head_user_id: str(v) })} />
        <SearchField label="Department manager" options={personOpts(f.manager_user_id, dept?.manager_name)}
          value={num(f.manager_user_id)} onChange={(v) => set({ manager_user_id: str(v) })} />
      </div>
      <MoreOptions label="More details" open={extraFilled || undefined}>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <Field label="Code" hint="Optional short unique code, e.g. ENG">
            <Input value={f.code} maxLength={32} onChange={(e) => set({ code: e.target.value })} />
          </Field>
          <Field label="Description" className="sm:col-span-2">
            <Textarea value={f.description} onChange={(e) => set({ description: e.target.value })} />
          </Field>
          <Field label="Work categories" hint="Comma-separated, e.g. Development, Code review">
            <Input value={f.work_categories} onChange={(e) => set({ work_categories: e.target.value })} />
          </Field>
          <Field label="Assessment categories" hint="Comma-separated">
            <Input value={f.assessment_categories} onChange={(e) => set({ assessment_categories: e.target.value })} />
          </Field>
          <Field label="Targets" className="sm:col-span-2" hint="Department objectives or KPIs for the period">
            <Textarea value={f.targets} onChange={(e) => set({ targets: e.target.value })} />
          </Field>
        </div>
      </MoreOptions>
    </Dialog>
  );
}
