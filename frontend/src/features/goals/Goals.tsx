import { useState } from "react";
import { PersonAvatar } from "@/features/employees/PersonAvatar";
import { useQuery } from "@tanstack/react-query";
import { Plus, Target } from "lucide-react";
import {
  Badge, Button, Card, Dialog, EmptyState, ErrorBox, Field, Input, KeyValue, Loading, PageHeader, ProgressBar, Select,
  StatusBadge, Table, TBody, Td, Textarea, Th, THead,
} from "@/components/ui";
import { get, post, put, qs } from "@/services/api-client";
import { useAction, useDepartments, useEmployeeOptions, useSkills } from "@/hooks/useApi";
import { fmtDate, fmtDateTime, titleCase } from "@/utils";
import { EvidenceLink, GOAL_STATUSES, GOAL_TYPES, num, todayIso } from "@/components/shared/performance";
import { DataPagination } from "@/components/ui";
import { useListParams, useSearchParam } from "@/hooks/useListParams";

const GOAL_SORTS = [
  ["due_date", "Due date (earliest first)"], ["-due_date", "Due date (latest first)"], ["title", "Title (A–Z)"],
  ["employee", "Employee (A–Z)"], ["status", "Status"], ["-updated", "Recently updated"],
] as const;

export default function Goals() {
  const lp = useListParams();
  const userId = lp.get("user_id");
  const deptId = lp.get("department_id");
  const status = lp.get("status");
  const sort = lp.get("sort", "due_date");
  const [search, setSearch] = useSearchParam(lp);
  const [editing, setEditing] = useState<any | null>(null);
  const [viewing, setViewing] = useState<number | null>(null);
  const [verifying, setVerifying] = useState<any | null>(null);
  const employees = useEmployeeOptions();
  const depts = useDepartments();

  const filters = { user_id: userId, department_id: deptId, status, q: lp.get("q"), sort };
  const goals = useQuery({
    queryKey: ["goals", "paged", filters, lp.page, lp.pageSize],
    queryFn: () => get<{ items: any[]; total: number }>(`/goals${qs({ ...filters, page: lp.page, page_size: lp.pageSize })}`),
    placeholderData: (prev) => prev,
  });
  const rows = goals.data?.items ?? [];

  return (
    <div>
      <PageHeader title="Goals & Targets"
        description="Set measurable goals for employees or whole departments. Employees report progress; achievement counts towards performance only once you verify it."
        actions={<Button onClick={() => setEditing({})}><Plus className="h-4 w-4" />New goal</Button>} />

      <Card className="mb-4 grid grid-cols-1 gap-3 p-4 md:grid-cols-3">
        <Field label="Search" className="md:col-span-2">
          <Input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Goal title or employee name" aria-label="Search goals" />
        </Field>
        <Field label="Sort by">
          <Select value={sort} onChange={(e) => lp.set({ sort: e.target.value === "due_date" ? "" : e.target.value })}>
            {GOAL_SORTS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </Select>
        </Field>
        <Field label="Employee">
          <Select value={userId} onChange={(e) => lp.set({ user_id: e.target.value })}>
            <option value="">All employees</option>
            {employees.data?.map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}
          </Select>
        </Field>
        <Field label="Department">
          <Select value={deptId} onChange={(e) => lp.set({ department_id: e.target.value })}>
            <option value="">All departments</option>
            {depts.data?.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
          </Select>
        </Field>
        <Field label="Status">
          <Select value={status} onChange={(e) => lp.set({ status: e.target.value })}>
            <option value="">Any status</option>
            {GOAL_STATUSES.map((s) => <option key={s} value={s}>{titleCase(s)}</option>)}
          </Select>
        </Field>
      </Card>

      <Card>
        {goals.isLoading ? <Loading /> : goals.error ? <div className="p-4"><ErrorBox error={goals.error} /></div> :
          !rows.length ? (
            <EmptyState icon={<Target />} title="No goals found" description="Create a goal with a measurable target for an employee or a department."
              action={<Button onClick={() => setEditing({})}><Plus className="h-4 w-4" />New goal</Button>} />
          ) : (
            <Table>
              <THead><Th>Goal</Th><Th>Owner</Th><Th>Type</Th><Th>Progress</Th><Th>Due</Th><Th>Status</Th><Th>Verified</Th><Th /></THead>
              <TBody>
                {rows.map((g) => (
                  <tr key={g.id}>
                    <Td>
                      <button className="text-left font-medium text-slate-900 hover:text-accent-700 hover:underline" onClick={() => setViewing(g.id)}>{g.title}</button>
                      {g.skill && <div className="text-[11px] text-slate-500">Skill: {g.skill}</div>}
                    </Td>
                    <Td>{g.employee
                      ? <span className="inline-flex items-center gap-2"><PersonAvatar name={g.employee} seed={g.user_id} size="sm" />{g.employee}</span>
                      : <span>{g.department} <Badge tone="slate">Department</Badge></span>}</Td>
                    <Td className="text-xs">{titleCase(g.goal_type)}</Td>
                    <Td className="w-40">
                      <ProgressBar value={g.progress_pct} />
                      <div className="mt-1 text-[11px] tabular-nums text-slate-500">{num(g.current_value)} / {num(g.target_value)} {g.unit ?? ""} · {num(g.progress_pct)}%</div>
                    </Td>
                    <Td className="whitespace-nowrap">{fmtDate(g.due_date)}</Td>
                    <Td><StatusBadge status={g.status} /></Td>
                    <Td className="figure">{g.verified_achievement != null ? `${num(g.verified_achievement)}%` : <span className="text-slate-400">—</span>}</Td>
                    <Td className="whitespace-nowrap text-right">
                      {!["verified", "cancelled"].includes(g.status) && <>
                        <Button variant="ghost" size="sm" onClick={() => setEditing(g)}>Edit</Button>
                        <Button variant="secondary" size="sm" onClick={() => setVerifying(g)}>Verify</Button>
                      </>}
                    </Td>
                  </tr>
                ))}
              </TBody>
            </Table>
          )}
        {goals.data && goals.data.total > 0 && (
          <DataPagination {...lp.pager(goals.data.total)} />
        )}
      </Card>

      {editing && <GoalDialog goal={editing} onClose={() => setEditing(null)} />}
      {viewing && <GoalDetailDialog id={viewing} onClose={() => setViewing(null)} />}
      {verifying && <VerifyGoalDialog goal={verifying} onClose={() => setVerifying(null)} />}
    </div>
  );
}

function GoalDialog({ goal, onClose }: { goal: any; onClose: () => void }) {
  const employees = useEmployeeOptions();
  const depts = useDepartments();
  const skills = useSkills();
  const isEdit = !!goal.id;
  const [ownerType, setOwnerType] = useState<"employee" | "department">(goal.id && !goal.user_id ? "department" : "employee");
  const [f, setF] = useState({
    title: goal.title ?? "", description: goal.description ?? "", goal_type: goal.goal_type ?? "monthly",
    user_id: goal.user_id ? String(goal.user_id) : "", department_id: goal.department_id ? String(goal.department_id) : "",
    skill_id: goal.skill_id ? String(goal.skill_id) : "", measurement: goal.measurement ?? "",
    target_value: goal.target_value != null ? String(goal.target_value) : "100", unit: goal.unit ?? "",
    start_date: goal.start_date ?? todayIso(), due_date: goal.due_date ?? "",
  });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF((x) => ({ ...x, [k]: e.target.value }));
  const save = useAction((b: any) => (isEdit ? put(`/goals/${goal.id}`, b) : post("/goals", b)), {
    success: isEdit ? "Goal updated" : "Goal created", invalidate: [["goals"]], onSuccess: onClose,
  });

  const submit = () => {
    const e: Record<string, string> = {};
    if (!f.title.trim()) e.title = "Title is required";
    if (ownerType === "employee" && !f.user_id) e.owner = "Choose an employee";
    if (ownerType === "department" && !f.department_id) e.owner = "Choose a department";
    if (!(Number(f.target_value) > 0)) e.target_value = "Target must be greater than 0";
    if (!f.start_date) e.start_date = "Required";
    if (!f.due_date) e.due_date = "Required";
    else if (f.start_date && f.due_date < f.start_date) e.due_date = "Due date must be after the start date";
    setErrors(e);
    if (Object.keys(e).length) return;
    save.mutate({
      title: f.title.trim(), description: f.description || null, goal_type: f.goal_type,
      user_id: ownerType === "employee" ? Number(f.user_id) : null,
      department_id: ownerType === "department" ? Number(f.department_id) : (f.department_id ? Number(f.department_id) : null),
      skill_id: f.skill_id ? Number(f.skill_id) : null, measurement: f.measurement || null,
      target_value: Number(f.target_value), unit: f.unit.trim() || null, start_date: f.start_date, due_date: f.due_date,
    });
  };

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={isEdit ? "Edit goal" : "New goal"} wide
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button loading={save.isPending} onClick={submit}>{isEdit ? "Save changes" : "Create goal"}</Button></>}>
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <Field label="Title *" error={errors.title} className="md:col-span-2"><Input value={f.title} onChange={set("title")} maxLength={200} /></Field>
        <Field label="Description" className="md:col-span-2"><Textarea value={f.description} onChange={set("description")} /></Field>
        <Field label="Goal type">
          <Select value={f.goal_type} onChange={set("goal_type")}>{GOAL_TYPES.map((t) => <option key={t} value={t}>{titleCase(t)}</option>)}</Select>
        </Field>
        <Field label="Assign to">
          <Select value={ownerType} onChange={(e) => setOwnerType(e.target.value as any)} disabled={isEdit}>
            <option value="employee">An employee</option>
            <option value="department">A whole department</option>
          </Select>
        </Field>
        {ownerType === "employee" ? (
          <Field label="Employee *" error={errors.owner}>
            <Select value={f.user_id} onChange={set("user_id")} disabled={isEdit}>
              <option value="">Select…</option>
              {employees.data?.map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}
            </Select>
          </Field>
        ) : (
          <Field label="Department *" error={errors.owner} hint="Department goals are visible read-only to all its members">
            <Select value={f.department_id} onChange={set("department_id")}>
              <option value="">Select…</option>
              {depts.data?.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
            </Select>
          </Field>
        )}
        <Field label="Related skill">
          <Select value={f.skill_id} onChange={set("skill_id")}>
            <option value="">None</option>
            {skills.data?.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </Select>
        </Field>
        <Field label="Measurement criteria" className="md:col-span-2" hint="How achievement will be measured and verified">
          <Textarea value={f.measurement} onChange={set("measurement")} />
        </Field>
        <Field label="Target value *" error={errors.target_value}><Input type="number" min={0} step="any" value={f.target_value} onChange={set("target_value")} /></Field>
        <Field label="Unit" hint="e.g. %, tickets, modules"><Input value={f.unit} onChange={set("unit")} maxLength={32} /></Field>
        <Field label="Start date *" error={errors.start_date}><Input type="date" value={f.start_date} onChange={set("start_date")} /></Field>
        <Field label="Due date *" error={errors.due_date}><Input type="date" value={f.due_date} onChange={set("due_date")} /></Field>
      </div>
    </Dialog>
  );
}

function GoalDetailDialog({ id, onClose }: { id: number; onClose: () => void }) {
  const q = useQuery({ queryKey: ["goal", id], queryFn: () => get<any>(`/goals/${id}`) });
  const g = q.data;
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={g?.title ?? "Goal"} wide>
      {q.isLoading ? <Loading /> : q.error ? <ErrorBox error={q.error} /> : (
        <div className="space-y-5">
          <KeyValue items={[
            ["Owner", g.employee ?? `${g.department ?? "—"} (department)`], ["Type", titleCase(g.goal_type)],
            ["Status", <StatusBadge status={g.status} />], ["Related skill", g.skill],
            ["Target", `${num(g.target_value)} ${g.unit ?? ""}`], ["Current", `${num(g.current_value)} ${g.unit ?? ""} (${num(g.progress_pct)}%)`],
            ["Period", `${fmtDate(g.start_date)} – ${fmtDate(g.due_date)}`],
            ["Verified achievement", g.verified_achievement != null ? `${num(g.verified_achievement)}% on ${fmtDate(g.verified_at)}` : "Not verified"],
          ]} />
          {g.measurement && <div><div className="text-xs font-medium text-slate-500">Measurement criteria</div><p className="mt-0.5 whitespace-pre-wrap text-sm">{g.measurement}</p></div>}
          {g.description && <div><div className="text-xs font-medium text-slate-500">Description</div><p className="mt-0.5 whitespace-pre-wrap text-sm">{g.description}</p></div>}
          <div>
            <div className="mb-2 text-sm font-semibold text-slate-900">Progress history</div>
            {!g.updates?.length ? <p className="text-sm text-slate-400">No progress reported yet.</p> : (
              <ol className="divide-y divide-slate-100 rounded-md border border-slate-200">
                {g.updates.map((u: any) => (
                  <li key={u.id} className="px-3 py-2 text-sm">
                    <div className="flex items-center gap-2">
                      <span className="font-medium">{u.author ?? "—"}</span>
                      {u.value != null && <Badge tone="blue">Value {num(u.value)} {g.unit ?? ""}</Badge>}
                      <span className="ml-auto text-xs text-slate-400">{fmtDateTime(u.at)}</span>
                    </div>
                    {u.comment && <p className="mt-0.5 whitespace-pre-wrap text-slate-600">{u.comment}</p>}
                    {u.evidence_url && <div className="mt-0.5 text-xs"><EvidenceLink url={u.evidence_url} /></div>}
                  </li>
                ))}
              </ol>
            )}
          </div>
        </div>
      )}
    </Dialog>
  );
}

function VerifyGoalDialog({ goal, onClose }: { goal: any; onClose: () => void }) {
  const [pct, setPct] = useState(String(Math.round(goal.progress_pct ?? 0)));
  const [status, setStatus] = useState("verified");
  const [comment, setComment] = useState("");
  const [err, setErr] = useState("");
  const verify = useAction((b: any) => post(`/goals/${goal.id}/verify`, b), {
    success: "Goal closed", invalidate: [["goals"], ["goal", goal.id]], onSuccess: onClose,
  });
  const submit = () => {
    const n = Number(pct);
    if (status !== "cancelled" && (pct === "" || isNaN(n) || n < 0 || n > 150)) return setErr("Enter an achievement between 0 and 150%");
    setErr("");
    verify.mutate({ achievement_pct: status === "cancelled" ? 0 : n, status, comment: comment.trim() || null });
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={`Verify goal: ${goal.title}`}
      description="This closes the goal. The confirmed achievement is what counts in the monthly performance calculation."
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button loading={verify.isPending} onClick={submit}>Confirm</Button></>}>
      <div className="space-y-4">
        <div className="rounded-md bg-slate-50 px-3 py-2 text-sm text-slate-600">
          Reported: {num(goal.current_value)} / {num(goal.target_value)} {goal.unit ?? ""} ({num(goal.progress_pct)}%)
        </div>
        <Field label="Outcome">
          <Select value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="verified">Verified (achieved / partially achieved)</option>
            <option value="missed">Missed</option>
            <option value="cancelled">Cancelled (excluded from performance)</option>
          </Select>
        </Field>
        {status !== "cancelled" && (
          <Field label="Confirmed achievement %" error={err} hint="0–150%. Values above 100% are capped at 100 in the performance score.">
            <Input type="number" min={0} max={150} value={pct} onChange={(e) => setPct(e.target.value)} />
          </Field>
        )}
        <Field label="Comment"><Textarea value={comment} onChange={(e) => setComment(e.target.value)} /></Field>
      </div>
    </Dialog>
  );
}
