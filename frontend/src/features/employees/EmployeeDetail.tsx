import { useEffect, useState, type ReactNode } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import { ArrowDown, ArrowLeft, ArrowRight, ArrowUp, ClipboardList, GraduationCap, History, ListChecks, Pencil, TrendingUp, X } from "lucide-react";
import {
  Badge, Button, Card, CardHeader, Checkbox, ConfirmButton, Dialog, DialogClose, EmptyState, ErrorBox, Field, Input, KeyValue, LevelPips, Loading,
  MoreOptions, PageHeader, SearchField, Select, StatusBadge, Table, TBody, Tabs, TabsContent, TabsList, TabsTrigger, Td, Textarea, Th, THead,
} from "@/components/ui";
import { isDirty } from "@/hooks/useUnsavedGuard";
import { SkillHistoryChart, SkillIntelligenceTable, StrengthsAndWeaknesses } from "@/features/skills/components";
import { skillsApi, type MatrixRow } from "@/features/skills/api";
import { api, get, post, put } from "@/services/api-client";
import { SkillSources } from "@/features/skills/SkillSources";
import { useAuth } from "@/contexts/AuthContext";
import { useAction, useDepartments, useDesignations, useEmployeeOptions } from "@/hooks/useApi";
import { fmtDate, fmtDateTime, titleCase } from "@/utils";
import { InlineError, LevelSelect, num, useLevelNames } from "@/components/shared/organization";
import { PersonAvatar } from "./PersonAvatar";
import { TempPasswordRows } from "./TempPassword";
import { EmployeeExpertiseCard } from "@/features/expertise/Expertise";
import { PerformanceSection } from "./PerformanceSection";

export default function EmployeeDetail() {
  const { id } = useParams();
  const uid = Number(id);
  const { can, me } = useAuth();
  const [editOpen, setEditOpen] = useState(false);
  const [sp, setSp] = useSearchParams();
  const q = useQuery({ queryKey: ["employee", uid], queryFn: () => get(`/employees/${uid}`) });
  const e = q.data;
  const action = useAction((a: string) => post(`/employees/${uid}/${a}`), {
    success: (r: any) => `Done. Account status: ${titleCase(r?.status)}`, invalidate: [["employee", uid], ["employees"], ["employee-options"]],
  });

  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  if (!e) return null;
  const manage = can("employees.manage");
  const self = me?.user.id === uid;
  const showPerf = !self && (can("reports.view") || can("employees.view"));
  const tab = showPerf && sp.get("tab") === "performance" ? "performance" : "profile";
  const setTab = (t: string) => setSp((cur) => { const n = new URLSearchParams(cur); if (t === "profile") n.delete("tab"); else n.set("tab", t); return n; }, { replace: true });

  return (
    <div>
      <Link to="/admin/employees" className="mb-3 inline-flex items-center gap-1 text-xs text-slate-500 hover:text-slate-800">
        <ArrowLeft className="h-3.5 w-3.5" /> Employees
      </Link>
      <PageHeader title={e.full_name}
        description={<span className="inline-flex flex-wrap items-center gap-2">{e.email}<StatusBadge status={e.status} />{e.designation && <span>· {e.designation}</span>}{e.department && <span>· {e.department}</span>}</span>}
        actions={<>
          <Button asChild variant="secondary" size="sm"><Link to={`/admin/work?assignee_id=${uid}`}><ClipboardList className="h-3.5 w-3.5" /> Work</Link></Button>
          <Button asChild variant="secondary" size="sm"><Link to={`/admin/development?user_id=${uid}`}><GraduationCap className="h-3.5 w-3.5" /> Development</Link></Button>
          {manage && <Button size="sm" onClick={() => setEditOpen(true)}><Pencil className="h-3.5 w-3.5" /> Edit profile</Button>}
        </>} />

      <Tabs value={tab} onValueChange={setTab}>
      {showPerf && (
        <TabsList variant="underline" className="mb-5">
          <TabsTrigger value="profile">Profile</TabsTrigger>
          <TabsTrigger value="performance"><TrendingUp /> Performance</TabsTrigger>
        </TabsList>
      )}
      <TabsContent value="performance">{tab === "performance" && <PerformanceSection uid={uid} />}</TabsContent>
      <TabsContent value="profile">
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader title="Profile" />
          <div className="p-5">
            <div className="mb-5 flex items-center gap-4 border-b border-slate-100 pb-5">
              <PersonAvatar name={e.full_name} seed={e.id ?? uid} size="lg" />
              <div className="min-w-0">
                <div className="truncate text-base font-semibold text-slate-900">{e.full_name}</div>
                <div className="truncate text-sm text-slate-500">{[e.designation, e.department].filter(Boolean).join(" · ") || e.email}</div>
              </div>
            </div>
            <KeyValue items={[
              ["Employee ID", e.employee_code], ["E-mail", e.email], ["Department", e.department], ["Designation", e.designation],
              ["Manager", e.manager_id ? <Link className="text-accent-700 hover:underline" to={`/admin/employees/${e.manager_id}`}>{e.manager ?? `#${e.manager_id}`}</Link> : null],
              ["Joining date", e.joining_date ? fmtDate(e.joining_date) : null], ["Phone", e.phone],
              ["E-mail verified", e.email_verified ? "Yes" : "No"], ["Last login", e.last_login_at ? fmtDateTime(e.last_login_at) : "Never"],
              ["Roles", <div className="flex flex-wrap gap-1">{e.roles.map((r: string) => <Badge key={r} tone={r === "employee" ? "slate" : "blue"}>{titleCase(r)}</Badge>)}</div>],
            ]} />
          </div>
        </Card>
        {manage ? (
          <Card>
            <CardHeader title="Account actions" />
            <div className="divide-y divide-slate-100 px-5 py-2 text-sm [&>*]:py-3">
              {e.status === "inactive" ? (
                <ActionRow text="Restore access for this account.">
                  <ConfirmButton title="Reactivate account?" confirmLabel="Reactivate" message={`${e.full_name} will be able to sign in again (or finish activation if they never did).`}
                    onConfirm={() => action.mutateAsync("reactivate")}>Reactivate</ConfirmButton>
                </ActionRow>
              ) : (
                <ActionRow text="Block sign-in and end all sessions. History is kept.">
                  <ConfirmButton title="Deactivate account?" variant="danger" confirmLabel="Deactivate" disabled={self}
                    message={`${e.full_name} will be signed out everywhere and will not be able to sign in until reactivated.`}
                    onConfirm={() => action.mutateAsync("deactivate")}>Deactivate</ConfirmButton>
                </ActionRow>
              )}
              {e.status === "invited" && (
                <ActionRow text="Send a fresh activation link by e-mail.">
                  <ConfirmButton title="Resend invitation?" confirmLabel="Resend" message={`A new activation link will be e-mailed to ${e.email}. Earlier links stop working.`}
                    onConfirm={() => action.mutateAsync("resend-invite")}>Resend invite</ConfirmButton>
                </ActionRow>
              )}
              {e.status === "invited" && e.invitation?.open && (
                <ActionRow text="Stop the open activation link from working (the account stays, pending activation).">
                  <ConfirmButton title="Cancel invitation?" confirmLabel="Cancel invitation" message="The activation link stops working. You can invite again later."
                    onConfirm={() => action.mutateAsync("cancel-invite")}>Cancel invite</ConfirmButton>
                </ActionRow>
              )}
              <ActionRow text={e.status === "active" ? "Sign out everywhere and e-mail a password reset link." : "Sign out all sessions."}>
                <ConfirmButton title="Reset access?" confirmLabel="Reset access"
                  message={<>All of {e.full_name}'s sessions will end immediately{e.status === "active" ? " and a password reset link will be e-mailed" : ""}.</>}
                  onConfirm={() => action.mutateAsync("reset-access")}>Reset access</ConfirmButton>
              </ActionRow>
              {["active", "invited", "pending_activation"].includes(e.status) && !self && (
                <TempPasswordRows uid={uid} name={e.full_name} hasTemp={!!e.has_temp_password} />
              )}
            </div>
          </Card>
        ) : <div />}
      </div>
      {e.status !== "deleted" && <EmployeeExpertiseCard uid={uid} name={e.full_name} canManage={manage} />}
      {can("roles.manage") && <RolesCard uid={uid} current={e.roles} />}
      <SkillMatrix uid={uid} canRate={can("skills.rate")} isSelf={self} />
      <Memberships uid={uid} />
      {can("employees.delete") && !self && <DeleteUser uid={uid} name={e.full_name} />}
        <div className="mt-5"><SkillSources userId={uid} /></div>
      </TabsContent>
      </Tabs>
      <EditDialog open={editOpen} onOpenChange={setEditOpen} emp={e} />
    </div>
  );
}

function ActionRow({ text, children }: { text: string; children: ReactNode }) {
  return <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2"><span className="min-w-[140px] flex-1 text-xs text-slate-500">{text}</span>{children}</div>;
}

// ---------------------------------------------------------------- edit

function EditDialog({ open, onOpenChange, emp }: { open: boolean; onOpenChange: (o: boolean) => void; emp: any }) {
  const init = () => ({
    full_name: emp.full_name ?? "", employee_code: emp.employee_code ?? "", department_id: emp.department_id ? String(emp.department_id) : "",
    designation_id: emp.designation_id ? String(emp.designation_id) : "", manager_id: emp.manager_id ? String(emp.manager_id) : "",
    joining_date: emp.joining_date ?? "", phone: emp.phone ?? "", participates: emp.participates == null ? "" : emp.participates ? "yes" : "no",
  });
  const [f, setF] = useState(init);
  const [base, setBase] = useState(init);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { if (open) { const i = init(); setF(i); setBase(i); setErr(null); } }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  const depts = useDepartments();
  const desigs = useDesignations(f.department_id ? Number(f.department_id) : null);
  const people = useEmployeeOptions();
  const set = (p: Partial<ReturnType<typeof init>>) => setF((x) => ({ ...x, ...p }));
  const save = useAction((b: any) => put(`/employees/${emp.id}`, b), {
    success: "Employee updated", invalidate: [["employee", emp.id], ["employees"], ["memberships", emp.id], ["employee-skills", emp.id]],
    onSuccess: () => { setBase(f); onOpenChange(false); },
  });
  const submit = () => {
    if (!f.full_name.trim()) { setErr("Name is required"); document.getElementById("emp-name")?.focus(); return; }
    setErr(null);
    save.mutate({
      full_name: f.full_name.trim(), employee_code: f.employee_code.trim() || null,
      department_id: f.department_id ? Number(f.department_id) : null, designation_id: f.designation_id ? Number(f.designation_id) : null,
      manager_id: f.manager_id ? Number(f.manager_id) : null, joining_date: f.joining_date || null, phone: f.phone.trim() || null, participates: f.participates ? f.participates === "yes" : null,
    });
  };
  const num = (v: string) => (v ? Number(v) : null);
  const str = (v: number | null) => (v ? String(v) : "");
  const desigOpts = (desigs.data ?? []).map((d) => ({ value: d.id, label: d.name }));
  if (f.designation_id && !desigOpts.some((d) => String(d.value) === f.designation_id)) desigOpts.unshift({ value: Number(f.designation_id), label: emp.designation ?? "Current" });
  const managerOpts = (people.data ?? []).filter((p) => p.id !== emp.id).map((p) => ({ value: p.id, label: p.full_name, hint: p.email }));
  if (f.manager_id && !managerOpts.some((p) => String(p.value) === f.manager_id)) managerOpts.unshift({ value: Number(f.manager_id), label: emp.manager ?? "Current manager", hint: "" });
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title={`Edit ${emp.full_name}`} wide dirty={isDirty(base, f)}
      description="Changing department or designation closes the current placement and starts a new one in the history."
      footer={<><DialogClose asChild><Button variant="secondary">Cancel</Button></DialogClose><Button onClick={submit} loading={save.isPending}>Save changes</Button></>}>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <Field label="Full name" error={err ?? undefined}><Input id="emp-name" value={f.full_name} onChange={(e) => { set({ full_name: e.target.value }); if (err) setErr(null); }}
          onBlur={() => !f.full_name.trim() && setErr("Name is required")} /></Field>
        <Field label="Employee ID"><Input value={f.employee_code} onChange={(e) => set({ employee_code: e.target.value })} /></Field>
        <SearchField label="Department" emptyLabel="Unassigned" options={(depts.data ?? []).map((d) => ({ value: d.id, label: d.name }))}
          value={num(f.department_id)} onChange={(v) => set({ department_id: str(v), designation_id: "" })} />
        <SearchField label="Designation" emptyLabel="Unassigned" options={desigOpts}
          value={num(f.designation_id)} onChange={(v) => set({ designation_id: str(v) })} />
        <SearchField label="Manager" options={managerOpts} value={num(f.manager_id)} onChange={(v) => set({ manager_id: str(v) })} />
      </div>
      <MoreOptions label="More details" open={!!(f.joining_date || f.phone || f.participates) || undefined}>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <Field label="Joining date"><Input type="date" value={f.joining_date} onChange={(e) => set({ joining_date: e.target.value })} /></Field>
          <Field label="Phone"><Input value={f.phone} onChange={(e) => set({ phone: e.target.value })} /></Field>
          <Field label="Takes examinations" className="sm:col-span-2" hint="People with an administrative role are left out of examinations for a department or for everyone, unless you say yes here. Naming somebody in an examination always works.">
            <Select value={f.participates} onChange={(e) => set({ participates: e.target.value })}><option value="">Decided by their role</option><option value="yes">Yes</option><option value="no">No</option></Select></Field>
        </div>
      </MoreOptions>
    </Dialog>
  );
}

// ---------------------------------------------------------------- roles

function RolesCard({ uid, current }: { uid: number; current: string[] }) {
  const { me } = useAuth();
  const roles = useQuery({ queryKey: ["role-options"], queryFn: () => get<any[]>("/roles/options") });
  const [sel, setSel] = useState<string[]>(current);
  useEffect(() => setSel(current), [current]);
  const save = useAction((codes: string[]) => put(`/employees/${uid}/roles`, codes), {
    success: "Roles updated. The employee's sessions were refreshed.", invalidate: [["employee", uid], ["employees"]],
  });
  const isSuper = !!me?.roles.includes("super_admin");
  const dirty = [...sel].sort().join() !== [...current].sort().join();
  return (
    <Card className="mt-5">
      <CardHeader title="Roles" description="Roles grant permissions. Changing roles signs the employee out of existing sessions."
        actions={<Button size="sm" disabled={!dirty} loading={save.isPending} onClick={() => save.mutate(sel)}>Save roles</Button>} />
      {roles.isLoading ? <Loading /> : roles.error ? <div className="p-4"><ErrorBox error={roles.error} /></div> : (
        <div className="grid grid-cols-1 gap-2 p-5 sm:grid-cols-2 lg:grid-cols-4">
          {roles.data?.map((r) => (
            <div key={r.id} title={r.description ?? undefined}>
              <Checkbox label={r.name} checked={r.code === "employee" || sel.includes(r.code)}
                disabled={r.code === "employee" || (r.code === "super_admin" && !isSuper)}
                onChange={(v) => setSel((s) => (v ? [...s, r.code] : s.filter((x) => x !== r.code)))} />
            </div>
          ))}
        </div>
      )}
    </Card>
  );
}

// ---------------------------------------------------------------- memberships

function Memberships({ uid }: { uid: number }) {
  const q = useQuery({ queryKey: ["memberships", uid], queryFn: () => get<any[]>(`/memberships/${uid}`) });
  return (
    <Card className="mt-5">
      <CardHeader title="Department & designation history" />
      {q.isLoading ? <Loading /> : q.error ? <div className="p-4"><ErrorBox error={q.error} /></div> : !q.data?.length ? (
        <EmptyState icon={<History />} title="No placements recorded" description="History starts when the employee is first placed in a department." />
      ) : (
        <Table>
          <THead><Th>Department</Th><Th>Designation</Th><Th>From</Th><Th>To</Th></THead>
          <TBody>
            {q.data.map((m) => (
              <tr key={m.id}>
                <Td><Link to={`/admin/departments/${m.department_id}`} className="text-slate-900 hover:text-accent-700">{m.department ?? `#${m.department_id}`}</Link></Td>
                <Td>{m.designation ?? "—"}</Td>
                <Td>{fmtDate(m.started_at)}</Td>
                <Td>{m.ended_at ? fmtDate(m.ended_at) : <Badge tone="green">Current</Badge>}</Td>
              </tr>
            ))}
          </TBody>
        </Table>
      )}
    </Card>
  );
}

// ---------------------------------------------------------------- skill matrix

function SkillMatrix({ uid, canRate, isSelf }: { uid: number; canRate: boolean; isSelf: boolean }) {
  const q = useQuery({ queryKey: ["employee-skills", uid], queryFn: () => get<any[]>(`/employees/${uid}/skills`) });
  const level = useLevelNames();
  const [rate, setRate] = useState<any | null>(null);
  const [evidence, setEvidence] = useState<any | null>(null);
  const [req, setReq] = useState<any | null>(null);
  const [drawer, setDrawer] = useState<any | null>(null);
  const manage = canRate && !isSelf;

  return (
    <Card className="mt-5">
      <CardHeader title="Skill matrix" description="Required level vs official current level, with self/manager ratings and supporting evidence." />
      {q.isLoading ? <Loading /> : q.error ? <div className="p-4"><ErrorBox error={q.error} /></div> : !q.data?.length ? (
        <EmptyState icon={<ListChecks />} title="No skills tracked" description="Define competencies for the employee's department or designation to start tracking." />
      ) : (
        <Table>
          <THead>
            <Th>Skill</Th><Th>Required</Th><Th>Current (official)</Th><Th className="text-center">Self</Th><Th className="text-center">Manager</Th>
            <Th className="text-center">Gap</Th><Th>Assessment indicator</Th><Th>Verified work</Th><Th>Last evaluated</Th><Th />
          </THead>
          <TBody>
            {q.data.map((s) => (
              <tr key={s.skill_id}>
                <Td>
                  <div className="font-medium text-slate-900">{s.skill}</div>
                  <div className="text-xs text-slate-500">Weight {num(s.weight, 1)} · {s.evidence_count} evidence</div>
                </Td>
                <Td>
                  {s.required_level ? (
                    <div><span className="tabular-nums">{s.required_level}</span> <span className="text-xs text-slate-500">{level(s.required_level)}</span>
                      <div className="text-[11px] text-slate-400">{titleCase(s.required_source)}</div></div>
                  ) : <span className="text-slate-400">Not required</span>}
                </Td>
                <Td>
                  <div className="flex items-center gap-1.5">
                    <LevelPips value={s.current_level} required={s.required_level} />
                    <TrendIcon trend={s.trend} />
                  </div>
                  <div className="text-xs text-slate-500">{s.current_level ? `${s.current_level} · ${level(s.current_level)}` : "Unrated"}</div>
                </Td>
                <Td className="text-center tabular-nums">{num(s.self_rating)}</Td>
                <Td className="text-center tabular-nums">{num(s.manager_rating)}</Td>
                <Td className="text-center">
                  {!s.required_level ? <span className="text-slate-400">—</span> : s.gap === 0 ? <Badge tone="teal">Met</Badge>
                    : <Badge tone={s.gap >= 2 ? "red" : "amber"}>−{s.gap}</Badge>}
                </Td>
                <Td>
                  {s.assessment_indicator ? (
                    <div><span className="tabular-nums">{s.assessment_indicator}</span> <span className="text-xs text-slate-500">{level(s.assessment_indicator)}</span>
                      <div className="text-[11px] text-slate-400">avg {num(s.assessment_average, 1)}% · {s.assessment_evidence_count} results</div></div>
                  ) : <span className="text-xs text-slate-400">{s.assessment_evidence_count ? `Insufficient (${s.assessment_evidence_count} result)` : "No results"}</span>}
                </Td>
                <Td>
                  {s.verified_work_count ? (
                    <div><span className="tabular-nums">{num(s.verified_work_quality, 2)}</span><span className="text-xs text-slate-500"> / 5 quality</span>
                      <div className="text-[11px] text-slate-400">{s.verified_work_count} verified item(s)</div></div>
                  ) : <span className="text-xs text-slate-400">None</span>}
                </Td>
                <Td className="whitespace-nowrap text-xs">{s.last_evaluated_at ? fmtDate(s.last_evaluated_at) : "—"}</Td>
                <Td>
                  <div className="flex justify-end gap-1">
                    {manage && <Button size="sm" variant="secondary" onClick={() => setRate(s)}>Rate</Button>}
                    {manage && <Button size="sm" variant="ghost" onClick={() => setEvidence(s)}>Add evidence</Button>}
                    {manage && <Button size="sm" variant="ghost" onClick={() => setReq(s)}>Requirement</Button>}
                    <Button size="sm" variant="ghost" onClick={() => setDrawer(s)}>History</Button>
                  </div>
                </Td>
              </tr>
            ))}
          </TBody>
        </Table>
      )}
      {!!q.data?.length && (
        <div className="space-y-4 border-t border-slate-100 p-4">
          <div>
            <h3 className="text-sm font-semibold text-slate-900">Skill intelligence</h3>
            <p className="text-xs text-slate-500">Previous level, improvement, assessment dates and learning recommended for verified gaps (modules mapped to each skill).</p>
          </div>
          <StrengthsAndWeaknesses uid={uid} />
          <SkillIntelligenceTable rows={q.data as MatrixRow[]} renderAction={(r) => (
            <Button size="sm" variant="ghost" onClick={() => setDrawer(r)}>History</Button>
          )} />
        </div>
      )}
      <RateDialog uid={uid} skill={rate} onClose={() => setRate(null)} />
      <EvidenceDialog uid={uid} skill={evidence} onClose={() => setEvidence(null)} />
      <RequirementDialog uid={uid} skill={req} onClose={() => setReq(null)} />
      <EvidenceDrawer uid={uid} skill={drawer} onClose={() => setDrawer(null)} />
    </Card>
  );
}

function TrendIcon({ trend }: { trend?: string | null }) {
  if (trend === "up") return <ArrowUp className="h-3.5 w-3.5 text-emerald-600" aria-label="Improved" />;
  if (trend === "down") return <ArrowDown className="h-3.5 w-3.5 text-red-600" aria-label="Declined" />;
  if (trend === "flat") return <ArrowRight className="h-3.5 w-3.5 text-slate-400" aria-label="Unchanged" />;
  return null;
}

const useEvidence = (uid: number, skillId?: number | null) =>
  useQuery({
    queryKey: ["skill-evidence", uid, skillId], enabled: !!skillId,
    queryFn: () => get<{ evidence: any[]; history: any[] }>(`/employees/${uid}/skills/${skillId}/evidence`),
  });

function RateDialog({ uid, skill, onClose }: { uid: number; skill: any | null; onClose: () => void }) {
  const [type, setType] = useState<"manager" | "official">("manager");
  const [lvl, setLvl] = useState<number | null>(null);
  const [reason, setReason] = useState("");
  const [ids, setIds] = useState<number[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const ev = useEvidence(uid, skill && type === "official" ? skill.skill_id : null);
  const level = useLevelNames();
  useEffect(() => {
    setType("manager"); setReason(""); setIds([]); setErr(null);
    setLvl(skill?.manager_rating ?? skill?.current_level ?? null);
  }, [skill]);
  const save = useAction((b: any) => post(`/employees/${uid}/skills/${skill?.skill_id}/rating`, b), {
    success: "Rating recorded", invalidate: [["employee-skills", uid], ["skill-evidence", uid]], onSuccess: onClose,
  });
  const increase = type === "official" && lvl != null && lvl > (skill?.current_level ?? 0);
  const submit = () => {
    if (!lvl) return setErr("Choose a level");
    if (!reason.trim()) return setErr("A reason is required");
    if (increase && !ids.length) return setErr("Select at least one evidence item to support an official increase");
    setErr(null);
    save.mutate({ rating_type: type, level: lvl, reason: reason.trim(), evidence_ids: type === "official" ? ids : [] });
  };
  return (
    <Dialog open={!!skill} onOpenChange={(o) => !o && onClose()} title={`Rate ${skill?.skill ?? ""}`} wide={type === "official"}
      description={`Current official level: ${skill?.current_level ? `${skill.current_level} · ${level(skill.current_level)}` : "unrated"}. Manager rating: ${skill?.manager_rating ?? "—"}.`}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button onClick={submit} loading={save.isPending}>Save rating</Button></>}>
      <div className="space-y-4">
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <Field label="Rating type">
            <Select value={type} onChange={(e) => { setType(e.target.value as "manager" | "official"); setErr(null); }}>
              <option value="manager">Manager rating (opinion)</option>
              <option value="official">Official level change</option>
            </Select>
          </Field>
          <Field label="Level *"><LevelSelect value={lvl ?? ""} allowEmpty emptyLabel="Select level…" onChange={setLvl} /></Field>
        </div>
        <Field label="Reason *" hint="Recorded in the rating history and audit log"><Textarea value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
        {type === "official" && (
          <div>
            <div className="label">Supporting evidence {increase && "*"}</div>
            <p className="mb-2 text-xs text-slate-500">
              Increases must cite evidence for this employee and skill. Advanced (4) and Expert (5) require at least two non-manager items (assessment, verified work or development).
            </p>
            {ev.isLoading ? <Loading /> : ev.error ? <ErrorBox error={ev.error} /> : !ev.data?.evidence.length ? (
              <div className="rounded-md border border-dashed border-slate-300 p-4 text-center text-sm text-slate-500">
                No evidence recorded yet. Add evidence first, or record a manager rating instead.
              </div>
            ) : (
              <div className="max-h-64 divide-y divide-slate-100 overflow-y-auto rounded-md border border-slate-200">
                {ev.data.evidence.map((x) => (
                  <label key={x.id} className="flex cursor-pointer items-start gap-3 px-3 py-2 hover:bg-slate-50">
                    <input type="checkbox" className="mt-0.5 h-4 w-4 rounded border-slate-300 text-accent-600" checked={ids.includes(x.id)}
                      onChange={(e) => setIds((s) => (e.target.checked ? [...s, x.id] : s.filter((i) => i !== x.id)))} />
                    <div className="min-w-0 flex-1 text-sm">
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge tone={x.source_type === "manager" ? "slate" : "teal"}>{titleCase(x.source_type)}</Badge>
                        {x.score != null && <span className="text-xs tabular-nums text-slate-600">{num(x.score, 1)}/100</span>}
                        <span className="text-xs text-slate-400">{fmtDateTime(x.at)}{x.recorded_by_name && ` · ${x.recorded_by_name}`}</span>
                      </div>
                      {x.note && <div className="mt-0.5 text-xs text-slate-600">{x.note}</div>}
                    </div>
                  </label>
                ))}
              </div>
            )}
          </div>
        )}
        {err && <InlineError error={err} />}
        <InlineError error={save.error} />
      </div>
    </Dialog>
  );
}

function EvidenceDialog({ uid, skill, onClose }: { uid: number; skill: any | null; onClose: () => void }) {
  const [type, setType] = useState("review");
  const [score, setScore] = useState("");
  const [note, setNote] = useState("");
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { setType("review"); setScore(""); setNote(""); setErr(null); }, [skill]);
  const save = useAction((b: any) => post(`/employees/${uid}/skills/${skill?.skill_id}/evidence`, b), {
    success: "Evidence recorded", invalidate: [["employee-skills", uid], ["skill-evidence", uid]], onSuccess: onClose,
  });
  const submit = () => {
    if (!note.trim()) return setErr("Describe the evidence");
    const sc = score.trim() === "" ? null : Number(score);
    if (sc !== null && (Number.isNaN(sc) || sc < 0 || sc > 100)) return setErr("Score must be between 0 and 100");
    setErr(null);
    save.mutate({ source_type: type, score: sc, note: note.trim() });
  };
  return (
    <Dialog open={!!skill} onOpenChange={(o) => !o && onClose()} title={`Add evidence · ${skill?.skill ?? ""}`}
      description="A structured competency-review note that can later support an official level change."
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button onClick={submit} loading={save.isPending}>Record evidence</Button></>}>
      <div className="space-y-4">
        <div className="grid grid-cols-2 gap-4">
          <Field label="Evidence type">
            <Select value={type} onChange={(e) => setType(e.target.value)}>
              <option value="review">Competency review</option>
              <option value="development">Development activity</option>
              <option value="work">Work observation</option>
              <option value="manager">Manager observation</option>
            </Select>
          </Field>
          <Field label="Score (0–100, optional)"><Input type="number" min={0} max={100} value={score} onChange={(e) => setScore(e.target.value)} /></Field>
        </div>
        <Field label="Review note *" hint="What was observed, in what context, and against which criteria">
          <Textarea rows={5} value={note} onChange={(e) => setNote(e.target.value)} />
        </Field>
        {err && <InlineError error={err} />}
        <InlineError error={save.error} />
      </div>
    </Dialog>
  );
}

function RequirementDialog({ uid, skill, onClose }: { uid: number; skill: any | null; onClose: () => void }) {
  const [lvl, setLvl] = useState<number | null>(null);
  useEffect(() => setLvl(skill?.required_source === "individual" ? skill.required_level : null), [skill]);
  const save = useAction((b: any) => put(`/employees/${uid}/skills/${skill?.skill_id}/requirement`, b), {
    success: () => (lvl ? "Requirement override saved" : "Requirement override removed"),
    invalidate: [["employee-skills", uid]], onSuccess: onClose,
  });
  return (
    <Dialog open={!!skill} onOpenChange={(o) => !o && onClose()} title={`Requirement override · ${skill?.skill ?? ""}`}
      description={`Currently required: ${skill?.required_level ?? "none"}${skill?.required_source ? ` (from ${skill.required_source})` : ""}. An individual override reflects responsibilities specific to this employee.`}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button loading={save.isPending} onClick={() => save.mutate({ required_level: lvl })}>Save</Button></>}>
      <Field label="Individual required level" hint="Choose “No override” to fall back to department/designation requirements">
        <LevelSelect value={lvl ?? ""} allowEmpty emptyLabel="No override" onChange={setLvl} />
      </Field>
      <InlineError error={save.error} />
    </Dialog>
  );
}

function SkillTrend({ uid, skillId }: { uid: number; skillId: number }) {
  const h = useQuery({ queryKey: ["skill-history", uid, skillId], queryFn: () => skillsApi.history(uid, skillId) });
  const series = h.data?.skills[0];
  if (h.isLoading) return <Loading />;
  if (h.error) return <ErrorBox error={h.error} />;
  if (!series || !series.points.length) return <p className="mb-6 text-xs text-slate-500">No official level changes or assessment results yet.</p>;
  return <div className="mb-6"><SkillHistoryChart series={series} height={200} /></div>;
}

function EvidenceDrawer({ uid, skill, onClose }: { uid: number; skill: any | null; onClose: () => void }) {
  const q = useEvidence(uid, skill?.skill_id);
  return (
    <DialogPrimitive.Root open={!!skill} onOpenChange={(o) => !o && onClose()}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="fixed inset-0 z-40 bg-navy-950/30" />
        <DialogPrimitive.Content className="fixed inset-y-0 right-0 z-50 flex w-full max-w-xl flex-col bg-white shadow-xl">
          <div className="flex items-start justify-between border-b border-slate-100 px-5 py-3.5">
            <div>
              <DialogPrimitive.Title className="text-sm font-semibold">{skill?.skill}</DialogPrimitive.Title>
              <DialogPrimitive.Description className="mt-0.5 text-xs text-slate-500">Evidence and rating history</DialogPrimitive.Description>
            </div>
            <DialogPrimitive.Close className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700" aria-label="Close"><X className="h-4 w-4" /></DialogPrimitive.Close>
          </div>
          <div className="flex-1 overflow-y-auto px-5 py-4">
            {q.isLoading ? <Loading /> : q.error ? <ErrorBox error={q.error} /> : q.data && (
              <>
                <h4 className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">Trend</h4>
                {skill && <SkillTrend uid={uid} skillId={skill.skill_id} />}
                <h4 className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">Rating history</h4>
                {q.data.history.length ? (
                  <ol className="mb-6 space-y-3">
                    {q.data.history.map((h) => (
                      <li key={h.id} className="border-l-2 border-slate-200 pl-3 text-sm">
                        <div className="flex flex-wrap items-center gap-2">
                          <Badge tone={h.rating_type === "official" ? "navy" : h.rating_type === "manager" ? "blue" : "slate"}>{titleCase(h.rating_type)}</Badge>
                          <span className="tabular-nums text-slate-800">{h.old_level ?? "—"} → {h.new_level}</span>
                          <span className="text-xs text-slate-400">{fmtDateTime(h.at)}{h.rater_name && ` · ${h.rater_name}`}</span>
                        </div>
                        {h.reason && <p className="mt-0.5 text-xs text-slate-600">{h.reason}</p>}
                        {h.evidence_ids?.length > 0 && <p className="mt-0.5 text-[11px] text-slate-400">Evidence: {h.evidence_ids.map((i: number) => `#${i}`).join(", ")}</p>}
                      </li>
                    ))}
                  </ol>
                ) : <p className="mb-6 text-sm text-slate-500">No ratings recorded.</p>}
                <h4 className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">Evidence</h4>
                {q.data.evidence.length ? (
                  <ul className="space-y-3">
                    {q.data.evidence.map((x) => (
                      <li key={x.id} className="rounded-md border border-slate-200 p-3 text-sm">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-[11px] text-slate-400">#{x.id}</span>
                          <Badge tone={x.source_type === "manager" ? "slate" : "teal"}>{titleCase(x.source_type)}</Badge>
                          {x.score != null && <span className="text-xs tabular-nums text-slate-700">{num(x.score, 1)}/100</span>}
                          <span className="text-xs text-slate-400">{fmtDateTime(x.at)}{x.recorded_by_name && ` · ${x.recorded_by_name}`}</span>
                        </div>
                        {x.note && <p className="mt-1 whitespace-pre-wrap text-xs text-slate-600">{x.note}</p>}
                      </li>
                    ))}
                  </ul>
                ) : <p className="text-sm text-slate-500">No evidence recorded.</p>}
              </>
            )}
          </div>
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}

/** Remove a person for good. Their records stay (exam attempts, reviews, audit) under "Deleted user #id"; type the
 * full name to confirm. */
function DeleteUser({ uid, name }: { uid: number; name: string }) {
  const [open, setOpen] = useState(false);
  const [typed, setTyped] = useState("");
  const nav = useNavigate();
  const matches = typed.trim().toLowerCase() === name.trim().toLowerCase();
  const remove = useAction(() => api(`/employees/${uid}`, { method: "DELETE", body: { confirm_name: typed.trim() } }), {
    success: `${name} was deleted. Their records are kept as "Deleted user #${uid}".`,
    invalidate: [["employees"], ["employee-options"]], onSuccess: () => nav("/admin/employees"),
  });
  const close = () => { setOpen(false); setTyped(""); };
  return (
    <Card className="mt-6 border-red-200">
      <CardHeader title="Delete employee" />
      <div className="flex flex-wrap items-center justify-between gap-3 px-5 pb-5 text-sm">
        <p className="max-w-2xl text-slate-600">Delete this person. They lose access immediately and their name, e-mail and profile are removed.
          Exam results, reviews and the audit log are kept under "Deleted user #{uid}". This cannot be undone.</p>
        <Button variant="danger" size="sm" onClick={() => setOpen(true)}>Delete employee</Button>
      </div>
      {open && (
        <Dialog open onOpenChange={(o) => !o && close()} title="Delete user?" description="This cannot be undone."
          footer={<><Button variant="secondary" onClick={close}>Cancel</Button>
            <Button variant="danger" disabled={!matches} loading={remove.isPending} onClick={() => remove.mutate(undefined)}>Delete user</Button></>}>
          <Field label={`Type "${name}" to confirm`}>
            <Input value={typed} onChange={(ev) => setTyped(ev.target.value)} autoFocus aria-label="Type the person's full name to confirm" />
          </Field>
        </Dialog>
      )}
    </Card>
  );
}
