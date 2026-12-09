/**
 * Quick setup (/admin/setup): one page, saved as you go through the real API.
 *   1. Organisation  - name only (time zone, default Asia/Kolkata, under "More details")
 *   2. Departments   - "Department name" + Add Department (Enter adds); Edit / Deactivate; each department lists its
 *                      designations with an inline "Add designation"
 *   3. Employees     - the Add employee form; bulk import is a secondary link
 * "Done" records the finish (POST /organization/setup-complete, when a department exists) and opens the dashboard.
 */
import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Lock, Plus } from "lucide-react";
import { Badge, Button, Card, CardHeader, ConfirmButton, EmptyState, ErrorBox, Field, Input, Loading } from "@/components/ui";
import { get, post, put, qs } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { useAction } from "@/hooks/useApi";
import { setOrgTimezone } from "@/utils";
import type { Page } from "@/features/organization/listing";
import { QuickAddPerson } from "@/features/employees/QuickAddPerson";
import { ORG_KEYS, useSetupStatus } from "./api";
import { accountState } from "./model";

export default function QuickSetup() {
  const { can } = useAuth();
  const nav = useNavigate();
  const status = useSetupStatus();
  const done = useAction(() => post("/organization/setup-complete"), { success: "Setup saved", invalidate: ORG_KEYS, onSuccess: () => nav("/admin") });
  if (!can("org.manage", "settings.manage")) {
    return <EmptyState icon={<Lock />} title="Setup is for administrators" description="You need the Manage organization or Manage system settings permission." />;
  }
  const finish = () => (can("org.manage") && (status.data?.counts.departments ?? 0) > 0 ? done.mutate(undefined) : nav("/admin"));
  return (
    <div className="mx-auto max-w-5xl space-y-5">
      <div>
        <h1 className="font-display text-2xl font-bold text-slate-900">Quick setup</h1>
        <p className="mt-1 text-sm text-slate-500">Name your organisation, add departments and add people. Everything is saved as you go.</p>
      </div>
      <OrgSection />
      <DepartmentsSection />
      <PeopleSection />
      <div className="flex justify-end"><Button size="lg" loading={done.isPending} onClick={finish}>Done</Button></div>
    </div>
  );
}

// ---------------------------------------------------------------- 1. organisation

function OrgSection() {
  const { can, refresh } = useAuth();
  const editable = can("org.manage");
  const q = useQuery({ queryKey: ["organization"], queryFn: () => get("/organization") });
  const [name, setName] = useState("");
  const [tz, setTz] = useState("Asia/Kolkata");
  const [more, setMore] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    const o = q.data?.organization;
    if (o) { setName(o.name === "My Organization" ? "" : o.name); setTz(o.timezone || "Asia/Kolkata"); }
  }, [q.data]);
  const zones = useMemo<string[]>(() => { try { return (Intl as any).supportedValuesOf?.("timeZone") ?? []; } catch { return []; } }, []);
  const save = useAction((b: any) => put("/organization", b), {
    success: "Organisation saved", invalidate: [["organization"], ["setup-status"]], onSuccess: (r: any) => { setOrgTimezone(r?.timezone); refresh(); },
  });
  const submit = () => {
    if (!name.trim()) return setErr("Enter the organisation name");
    setErr(null);
    save.mutate({ name: name.trim(), timezone: tz.trim() || "Asia/Kolkata" });
  };
  return (
    <Card>
      <CardHeader title="1. Organisation" />
      {q.isLoading ? <Loading /> : q.error ? <div className="p-4"><ErrorBox error={q.error} /></div> : (
        <fieldset disabled={!editable} className="space-y-2 p-5">
          <div className="flex flex-wrap items-start gap-2">
            <Field label="Organisation name" error={err ?? undefined} className="min-w-[16rem] flex-1">
              <Input value={name} onChange={(e) => setName(e.target.value)} onKeyDown={(e) => e.key === "Enter" && submit()} placeholder="e.g. Acme Ltd" />
            </Field>
            {editable && <div className="pt-6"><Button onClick={submit} loading={save.isPending}>Save</Button></div>}
          </div>
          <button type="button" className="text-xs font-semibold text-accent-700 hover:underline" aria-expanded={more} onClick={() => setMore(!more)}>{more ? "Fewer details" : "More details"}</button>
          {more && (
            <Field label="Time zone" hint="All dates and times are shown in this zone" className="max-w-sm">
              <Input list="qs-tz" value={tz} onChange={(e) => setTz(e.target.value)} />
            </Field>
          )}
          <datalist id="qs-tz">{zones.map((z) => <option key={z} value={z} />)}</datalist>
        </fieldset>
      )}
    </Card>
  );
}

// ---------------------------------------------------------------- 2. departments

type Dept = { id: number; name: string; description: string | null; code: string | null; parent_id: number | null; head_user_id: number | null;
  manager_user_id: number | null; work_categories: string[] | null; assessment_categories: string[] | null; targets: string | null; member_count: number };

function DepartmentsSection() {
  const { can } = useAuth();
  const manage = can("departments.manage");
  const depts = useQuery({ queryKey: ["departments", "setup"], queryFn: () => get<Dept[]>("/departments") });
  const desigs = useQuery({ queryKey: ["designations", "setup"], queryFn: () => get<{ id: number; name: string; department_ids: number[] }[]>("/designations") });
  const [name, setName] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const create = useAction((n: string) => post("/departments", { name: n }), { success: (d: any) => `${d.name} added`, invalidate: ORG_KEYS, onSuccess: () => setName("") });
  const add = () => {
    const n = name.trim();
    if (!n) return;
    if ((depts.data ?? []).some((d) => d.name.toLowerCase() === n.toLowerCase())) return setErr(`${n} already exists`);
    setErr(null);
    create.mutate(n);
  };
  const list = depts.data ?? [];
  return (
    <Card>
      <CardHeader title="2. Departments" description="Add each department, then the designations (job titles) used in it." />
      <div className="space-y-3 p-5">
        {manage && (
          <div className="flex flex-wrap items-start gap-2">
            <Field label="Department name" error={err ?? undefined} className="min-w-[16rem] flex-1">
              <Input value={name} placeholder="e.g. Engineering" onChange={(e) => { setName(e.target.value); setErr(null); }} onKeyDown={(e) => e.key === "Enter" && add()} />
            </Field>
            <div className="pt-6"><Button onClick={add} loading={create.isPending}><Plus className="h-4 w-4" /> Add Department</Button></div>
          </div>
        )}
        {depts.isLoading ? <Loading /> : depts.error ? <ErrorBox error={depts.error} /> : !list.length ? (
          <p className="rounded-control border border-dashed border-slate-300 px-4 py-6 text-center text-sm text-slate-500">No departments yet. Type a name above and press Enter.</p>
        ) : (
          <ul className="divide-y divide-slate-100 rounded-control border border-slate-200">
            {list.map((d) => <DeptRow key={d.id} d={d} manage={manage} designations={(desigs.data ?? []).filter((x) => x.department_ids.includes(d.id))} />)}
          </ul>
        )}
      </div>
    </Card>
  );
}

function DeptRow({ d, manage, designations }: { d: Dept; manage: boolean; designations: { id: number; name: string }[] }) {
  const { can } = useAuth();
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState(d.name);
  const [desig, setDesig] = useState("");
  // PUT replaces the department: every field this row does not edit is sent back unchanged.
  const rename = useAction(() => put(`/departments/${d.id}`, {
    name: name.trim(), code: d.code, parent_id: d.parent_id, description: d.description, head_user_id: d.head_user_id, manager_user_id: d.manager_user_id,
    work_categories: d.work_categories ?? [], assessment_categories: d.assessment_categories ?? [], targets: d.targets,
  }), { success: "Department renamed", invalidate: ORG_KEYS, onSuccess: () => setEditing(false) });
  const deactivate = useAction(() => post(`/departments/${d.id}/deactivate`), { success: `${d.name} deactivated`, invalidate: ORG_KEYS });
  const addDesig = useAction((n: string) => post(`/departments/${d.id}/designations`, { name: n }), {
    success: (x: any) => `${x.name} added to ${d.name}`, invalidate: ORG_KEYS, onSuccess: () => setDesig(""),
  });
  const onDesig = () => {
    const n = desig.trim();
    if (!n) return;
    if (designations.some((x) => x.name.toLowerCase() === n.toLowerCase())) return;
    addDesig.mutate(n);
  };
  return (
    <li className="space-y-2 px-4 py-3">
      <div className="flex flex-wrap items-center gap-2">
        {editing ? (
          <>
            <Input aria-label={`New name for ${d.name}`} className="max-w-xs" value={name} autoFocus onChange={(e) => setName(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && name.trim()) rename.mutate(undefined); if (e.key === "Escape") setEditing(false); }} />
            <Button size="sm" disabled={!name.trim()} loading={rename.isPending} onClick={() => rename.mutate(undefined)}>Save</Button>
            <Button size="sm" variant="ghost" onClick={() => { setEditing(false); setName(d.name); }}>Cancel</Button>
          </>
        ) : (
          <>
            <span className="font-semibold text-slate-900">{d.name}</span>
            <span className="text-xs text-slate-500">{d.member_count} {d.member_count === 1 ? "person" : "people"}</span>
            {manage && (
              <span className="ml-auto flex gap-1">
                <Button size="sm" variant="ghost" onClick={() => setEditing(true)}>Edit</Button>
                <ConfirmButton variant="ghost" title={`Deactivate ${d.name}?`} confirmLabel="Deactivate"
                  message="It disappears from dropdowns. People in it keep their placement and history." onConfirm={() => deactivate.mutateAsync(undefined)}>Deactivate</ConfirmButton>
              </span>
            )}
          </>
        )}
      </div>
      <div className="flex flex-wrap items-center gap-1.5">
        {designations.map((x) => <Badge key={x.id} tone="teal">{x.name}</Badge>)}
        {!designations.length && <span className="text-xs text-slate-500">No designations yet.</span>}
        {can("designations.manage") && (
          <span className="flex items-center gap-1">
            <Input aria-label={`Add a designation to ${d.name}`} className="h-control-sm w-44 text-xs" placeholder="Add designation, Enter" value={desig}
              onChange={(e) => setDesig(e.target.value)} onKeyDown={(e) => e.key === "Enter" && onDesig()} />
            <Button size="sm" variant="secondary" loading={addDesig.isPending} onClick={onDesig} aria-label={`Add designation to ${d.name}`}><Plus className="h-3.5 w-3.5" /></Button>
          </span>
        )}
      </div>
    </li>
  );
}

// ---------------------------------------------------------------- 3. employees

function PeopleSection() {
  const { can } = useAuth();
  const recent = useQuery({
    queryKey: ["employees", "setup-recent"], placeholderData: keepPreviousData,
    queryFn: () => get<Page<any>>(`/employees${qs({ sort: "-created", page: 1, page_size: 8 })}`),
  });
  if (!can("employees.manage")) return <Card className="p-5 text-sm text-slate-500">Adding employees needs the Manage employees permission.</Card>;
  return (
    <Card>
      <CardHeader title="3. Employees" actions={<Link className="text-xs font-semibold text-accent-700 hover:underline" to="/admin/people/employees?tab=import">Bulk import from a spreadsheet</Link>} />
      <div className="space-y-4 p-5">
        <QuickAddPerson />
        {recent.data && recent.data.total > 0 && (
          <div>
            <h3 className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-slate-500">Recently added · {recent.data.total} in total</h3>
            <ul className="divide-y divide-slate-100 rounded-control border border-slate-200 text-sm">
              {recent.data.items.map((e: any) => (
                <li key={e.id} className="flex flex-wrap items-center gap-2 px-3 py-1.5">
                  <span className="font-mono text-xs text-slate-500">{e.employee_code ?? "—"}</span>
                  <Link to={`/admin/employees/${e.id}`} className="font-medium text-slate-900 hover:text-accent-700">{e.full_name}</Link>
                  <span className="text-xs text-slate-500">{[e.department, e.designation].filter(Boolean).join(" · ") || "Not placed"}</span>
                  <span className="ml-auto text-xs text-slate-600">{accountState(e).label}</span>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </Card>
  );
}
