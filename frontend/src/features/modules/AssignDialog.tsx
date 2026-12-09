/** Assign a module to departments, designations and people at once, seeing how many people it reaches first. */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Users } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { Button, Checkbox, Dialog, Field, Input, Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui";
import { useDepartments, useDesignations, useEmployeeOptions } from "@/hooks/useApi";
import { modulesApi } from "@/features/modules/api";

type Kind = "department" | "designation" | "user";
type Pick = Record<Kind, number[]>;

export function AssignDialog({ m, onClose, invalidate }: { m: { id: number; name: string; user_id?: number }; onClose: () => void; invalidate: unknown[][] }) {
  const depts = useDepartments();
  const desigs = useDesignations();
  const people = useEmployeeOptions();
  const qc = useQueryClient();
  const [picked, setPicked] = useState<Pick>({ department: [], designation: [], user: [] });
  const [filter, setFilter] = useState("");
  const [due, setDue] = useState("");
  const [busy, setBusy] = useState(false);
  const any = picked.department.length + picked.designation.length + picked.user.length > 0;
  const preview = useQuery({
    queryKey: ["module-assign-preview", m.id, picked], enabled: any,
    queryFn: () => modulesApi.assignPreview(m.id, { department_ids: picked.department, designation_ids: picked.designation, user_ids: picked.user }),
  });
  const toggle = (k: Kind, id: number, on: boolean) => setPicked((p) => ({ ...p, [k]: on ? [...p[k], id] : p[k].filter((x) => x !== id) }));
  const options: Record<Kind, { id: number; name: string }[]> = {
    department: (depts.data ?? []).map((d: any) => ({ id: d.id, name: d.name })),
    designation: (desigs.data ?? []).map((d: any) => ({ id: d.id, name: d.name })),
    user: (people.data ?? []).filter((p) => p.id !== m.user_id).map((p) => ({ id: p.id, name: p.full_name })),
  };

  const save = async () => {
    setBusy(true);
    try {
      let added = 0;
      for (const k of ["department", "designation", "user"] as Kind[]) {
        if (picked[k].length) added += (await modulesApi.assign(m.id, { target_type: k, target_ids: picked[k], due_date: due || null })).length;
      }
      invalidate.forEach((key) => qc.invalidateQueries({ queryKey: key as any }));
      toast.success(added ? `Assigned — ${preview.data?.new_people ?? 0} people get it now` : "Already assigned; due date updated");
      onClose();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const list = (k: Kind) => {
    const rows = options[k].filter((o) => o.name.toLowerCase().includes(filter.toLowerCase()));
    return (
      <ul className="max-h-64 space-y-1 overflow-y-auto rounded-lg border border-slate-100 p-2">
        {rows.map((o) => <li key={o.id}><Checkbox label={o.name} checked={picked[k].includes(o.id)} onChange={(v) => toggle(k, o.id, v)} /></li>)}
        {!rows.length && <li className="text-xs text-slate-500">Nothing matches.</li>}
      </ul>
    );
  };
  const count = (k: Kind) => (picked[k].length ? ` (${picked[k].length})` : "");
  return (
    <Dialog open onOpenChange={(o) => !o && !busy && onClose()} title={`Assign “${m.name}”`}
      description="Pick any mix of departments, designations and people. Removing an assignment later keeps everyone's progress and results."
      footer={<>
        <span className="mr-auto flex items-center gap-1.5 text-sm text-slate-700" aria-live="polite">
          <Users className="h-4 w-4 text-slate-400" />
          {!any ? "Choose who should get it" : preview.isFetching && !preview.data ? "Counting…"
            : preview.data ? <><b>{preview.data.people}</b>&nbsp;{preview.data.people === 1 ? "person" : "people"} will receive this module{preview.data.new_people !== preview.data.people && <span className="text-slate-500">&nbsp;({preview.data.new_people} new)</span>}</> : null}
        </span>
        <Button variant="secondary" disabled={busy} onClick={onClose}>Cancel</Button>
        <Button disabled={!any || preview.data?.people === 0} loading={busy} onClick={save}>Assign</Button>
      </>}>
      <Input value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="Filter" aria-label="Filter" className="mb-2" />
      <Tabs defaultValue="department">
        <TabsList>
          <TabsTrigger value="department">Departments{count("department")}</TabsTrigger>
          <TabsTrigger value="designation">Designations{count("designation")}</TabsTrigger>
          <TabsTrigger value="user">People{count("user")}</TabsTrigger>
        </TabsList>
        <TabsContent value="department">{list("department")}</TabsContent>
        <TabsContent value="designation">{list("designation")}</TabsContent>
        <TabsContent value="user">{list("user")}</TabsContent>
      </Tabs>
      <Field label="Due date (optional)" className="mt-3 w-48"><Input type="date" value={due} onChange={(e) => setDue(e.target.value)} /></Field>
    </Dialog>
  );
}
