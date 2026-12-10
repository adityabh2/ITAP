/**
 * The one "Add employee" form (quick setup page and People page). Required: Employee code, Employee name, Email ID,
 * Department, Designation (filtered to the department, "+ New designation" inline). Role defaults to Employee.
 * Joining date, manager, phone, extra roles and the invitation switch sit under "More details"; the invitation is on
 * by default when outgoing e-mail is configured. POST /employees re-checks everything and audits the creation.
 */
import { useEffect, useId, useRef, useState } from "react";
import { isDirty } from "@/hooks/useUnsavedGuard";
import { UserPlus } from "lucide-react";
import { Button, Checkbox, Field, Input, SearchField, SearchSelect } from "@/components/ui";
import { ApiError, post } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { useAction, useDepartments, useEmployeeOptions } from "@/hooks/useApi";
import { ORG_KEYS, useRoleOptions, useSetupStatus } from "@/features/setup/api";
import { DesignationPicker } from "@/features/setup/DesignationPicker";
import { duplicateField, EMAIL_RE, roleChoices } from "@/features/setup/model";
import { passwordProblem } from "@/features/authentication/password";
import { TempPasswordField, TempPasswordReveal } from "./TempPassword";

const blank = { employee_code: "", full_name: "", email: "", department_id: null as number | null, designation_id: null as number | null,
  joining_date: "", manager_id: null as number | null, phone: "", extra_roles: [] as string[], temp_password: "" };

/** `onDirtyChange` tells a surrounding dialog whether closing would lose typed details. */
export function QuickAddPerson({ onAdded, onDirtyChange }: { onAdded?: (r: any) => void; onDirtyChange?: (dirty: boolean) => void }) {
  const { can, me } = useAuth();
  const ids = useId();
  const [f, setF] = useState(blank);
  const [base, setBase] = useState(blank);
  const box = useRef<HTMLDivElement>(null);
  const dirty = isDirty(base, f);
  useEffect(() => onDirtyChange?.(dirty), [dirty, onDirtyChange]);
  const [more, setMore] = useState(false);
  const [invite, setInvite] = useState<boolean | null>(null);
  const [err, setErr] = useState<Record<string, string>>({});
  const [made, setMade] = useState<{ name: string; password: string } | null>(null);  // shown once after adding
  const depts = useDepartments();
  const people = useEmployeeOptions();
  const roles = useRoleOptions();
  const status = useSetupStatus();
  const emailOn = !!status.data?.email_configured;
  useEffect(() => { if (invite === null && status.data) setInvite(emailOn); }, [status.data, emailOn, invite]);
  const set = (p: Partial<typeof blank>) => { setF((x) => ({ ...x, ...p })); setErr((e) => { const n = { ...e }; Object.keys(p).forEach((k) => delete n[k]); return n; }); };
  const extra = roleChoices(roles.data ?? [], { canAssign: can("roles.manage"), isSuper: !!me?.roles.includes("super_admin") }).filter((r) => r.code !== "employee" && !r.disabled);

  const save = useAction((b: any) => post("/employees", b), {
    success: (r: any) => `${r.full_name} added${r.has_temp_password ? " with a temporary password" : invite ? " and invited" : ""}`, invalidate: ORG_KEYS,
    onSuccess: (r: any) => { setMade(f.temp_password ? { name: r.full_name, password: f.temp_password } : null); const next = { ...blank, department_id: f.department_id, designation_id: f.designation_id }; setF(next); setBase(next); setErr({}); onAdded?.(r); },
  });
  const add = () => {
    const e: Record<string, string> = {};
    if (!f.employee_code.trim()) e.employee_code = "Required";
    if (!f.full_name.trim()) e.full_name = "Required";
    if (!EMAIL_RE.test(f.email.trim())) e.email = f.email.trim() ? "Not a valid e-mail" : "Required";
    if (!f.department_id) e.department_id = "Required";
    if (!f.designation_id) e.designation_id = "Required";
    if (f.temp_password && passwordProblem(f.temp_password)) { e.temp_password = passwordProblem(f.temp_password)!; setMore(true); }
    setErr(e);
    if (Object.keys(e).length) {  // take the user to the first problem
      requestAnimationFrame(() => box.current?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus());
      return;
    }
    save.mutate({
      employee_code: f.employee_code.trim(), full_name: f.full_name.trim(), email: f.email.trim(), department_id: f.department_id,
      designation_id: f.designation_id, joining_date: f.joining_date || null, manager_id: f.manager_id, phone: f.phone.trim() || null,
      roles: ["employee", ...f.extra_roles], send_invite: !!invite && !f.temp_password, temp_password: f.temp_password || null,
    }, {
      onError: (x) => {
        if (x instanceof ApiError && x.status === 409) {
          const d = duplicateField(x.message);
          if (d.field) setErr({ [d.field]: d.text });
        }
      },
    });
  };
  const note = (k: string) => err[k] ? <p className="mt-1 text-xs text-red-600" role="alert">{err[k]}</p> : null;

  return (
    <div ref={box} className="space-y-3">
      <div className="grid grid-cols-1 items-start gap-3 sm:grid-cols-2 lg:grid-cols-[0.8fr_1.2fr_1.4fr_1.1fr_1.2fr_auto]">
        <Field label="Employee code" error={err.employee_code}><Input value={f.employee_code} onChange={(e) => set({ employee_code: e.target.value })} /></Field>
        <Field label="Employee name" error={err.full_name}><Input value={f.full_name} onChange={(e) => set({ full_name: e.target.value })} /></Field>
        <Field label="Email ID" error={err.email}><Input type="email" value={f.email} onChange={(e) => set({ email: e.target.value })} onKeyDown={(e) => e.key === "Enter" && add()} /></Field>
        <div>
          <label className="label" htmlFor={`${ids}d`}>Department</label>
          <SearchSelect id={`${ids}d`} allowEmpty={false} aria-invalid={!!err.department_id || undefined}
            options={(depts.data ?? []).map((d) => ({ value: d.id, label: d.name }))} value={f.department_id}
            placeholder={depts.data && !depts.data.length ? "Add a department first" : "Select…"}
            onChange={(v) => set({ department_id: v, designation_id: null })} />
          {note("department_id")}
        </div>
        <div>
          <label className="label" htmlFor={`${ids}g`}>Designation</label>
          <DesignationPicker id={`${ids}g`} departmentId={f.department_id} value={f.designation_id} invalid={!!err.designation_id} onChange={(v) => set({ designation_id: v })} />
          {note("designation_id")}
        </div>
        <div className="lg:pt-6"><Button onClick={add} loading={save.isPending}><UserPlus className="h-4 w-4" /> Add</Button></div>
      </div>
      <div className="flex flex-wrap items-center gap-3 text-xs text-slate-500">
        <span>Role: Employee{f.extra_roles.length ? ` + ${extra.filter((r) => f.extra_roles.includes(r.code)).map((r) => r.label).join(", ")}` : ""}. {f.temp_password ? "A temporary password is set and e-mailed." : invite ? "An invitation e-mail is sent." : emailOn ? "No invitation will be sent." : "E-mail is not configured, so no invitation is sent now; send it later from the profile."}</span>
        <button type="button" className="font-semibold text-accent-700 hover:underline" aria-expanded={more} onClick={() => setMore(!more)}>{more ? "Fewer details" : "More details"}</button>
        {!more && <button type="button" className="font-semibold text-accent-700 hover:underline" onClick={() => setMore(true)}>Set a temporary password</button>}
      </div>
      {made && <TempPasswordReveal password={made.password} who={made.name} />}
      {more && (
        <div className="grid grid-cols-1 gap-3 rounded-control border border-slate-200 p-3 sm:grid-cols-2 lg:grid-cols-4">
          <Field label="Joining date"><Input type="date" value={f.joining_date} onChange={(e) => set({ joining_date: e.target.value })} /></Field>
          <SearchField label="Manager" options={(people.data ?? []).map((p) => ({ value: p.id, label: p.full_name, hint: p.email }))} value={f.manager_id} onChange={(v) => set({ manager_id: v })} emptyLabel="None" />
          <Field label="Phone"><Input value={f.phone} onChange={(e) => set({ phone: e.target.value })} /></Field>
          <div className="space-y-1.5 pt-1">
            <Checkbox label="Send invitation e-mail" checked={!!invite && !f.temp_password} disabled={!!f.temp_password} onChange={setInvite} />
          </div>
          <div className="sm:col-span-2 lg:col-span-4">
            <TempPasswordField value={f.temp_password} onChange={(v) => set({ temp_password: v })} error={err.temp_password} />
          </div>
          {extra.length > 0 && (
            <Field label="Extra roles" className="sm:col-span-2 lg:col-span-4">
              <div className="flex flex-wrap gap-x-4 gap-y-1.5">
                {extra.map((r) => <Checkbox key={r.code} label={r.label} checked={f.extra_roles.includes(r.code)}
                  onChange={(v) => set({ extra_roles: v ? [...f.extra_roles, r.code] : f.extra_roles.filter((x) => x !== r.code) })} />)}
              </div>
            </Field>
          )}
        </div>
      )}
    </div>
  );
}
