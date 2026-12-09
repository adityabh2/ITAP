import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { CheckCircle2, GraduationCap, Plus, UserSearch } from "lucide-react";
import {
  Badge, Button, Card, CardHeader, ConfirmButton, Dialog, EmptyState, ErrorBox, Field, Input, Loading, PageHeader, ProgressBar,
  Select, StatusBadge, Textarea,
} from "@/components/ui";
import { get, post, put, qs } from "@/services/api-client";
import { useAction, useEmployeeOptions, useSkills } from "@/hooks/useApi";
import { fmtDate, PROFICIENCY, titleCase } from "@/utils";
import { ACTIVITY_TYPES } from "@/components/shared/performance";
import { DataPagination } from "@/components/ui";
import { ActivityRow, TrainingNote } from "@/features/development/components";
import { useListParams, useSearchParam } from "@/features/work/useListParams";

const PLAN_STATUS_TABS = [
  ["", "All"], ["recommended", "Awaiting approval"], ["active", "Active"], ["completed", "Completed"], ["cancelled", "Cancelled"],
] as const;
const PLAN_SORTS = [
  ["-updated", "Recently updated"], ["employee", "Employee (A–Z)"], ["title", "Title (A–Z)"], ["target_date", "Target date"], ["status", "Status"],
] as const;

export default function Development() {
  const lp = useListParams();
  const userId = lp.get("user_id");
  const status = lp.get("status");
  const sort = lp.get("sort", "-updated");
  const [search, setSearch] = useSearchParam(lp);
  const [newPlan, setNewPlan] = useState(false);
  const [addTo, setAddTo] = useState<{ plan: any; prefill?: any } | null>(null);
  const employees = useEmployeeOptions();
  const filters = { user_id: userId, status, q: lp.get("q"), sort };
  const plans = useQuery({
    queryKey: ["dev-plans", "paged", filters, lp.page, lp.pageSize],
    queryFn: () => get<{ items: any[]; total: number; status_counts: Record<string, number> }>(
      `/development/plans${qs({ ...filters, page: lp.page, page_size: lp.pageSize })}`),
    placeholderData: (prev) => prev,
  });
  const items = plans.data?.items ?? [];
  const counts = plans.data?.status_counts ?? {};
  const allCount = Object.values(counts).reduce((a, b) => a + b, 0);

  return (
    <div>
      <PageHeader title="Development Plans" description="Plan targeted development for skill gaps: learning, mentoring, practice and supervised work."
        actions={<Button onClick={() => setNewPlan(true)}><Plus className="h-4 w-4" />New plan</Button>} />
      <TrainingNote />

      <div className="mb-4 flex flex-wrap gap-1 border-b border-slate-200">
        {PLAN_STATUS_TABS.map(([k, l]) => {
          const n = k ? counts[k] ?? 0 : allCount;
          return (
            <button key={k || "all"} onClick={() => lp.set({ status: k })}
              className={`-mb-px border-b-2 px-3 py-2 text-sm font-medium ${status === k ? "border-accent-600 text-slate-900" : "border-transparent text-slate-500 hover:text-slate-800"}`}>
              {l}{n ? ` (${n})` : ""}
            </button>
          );
        })}
      </div>

      <Card className="mb-4 grid grid-cols-1 gap-3 p-4 md:grid-cols-3">
        <Field label="Search">
          <Input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Plan title or employee name" aria-label="Search plans" />
        </Field>
        <Field label="Employee">
          <Select value={userId} onChange={(e) => lp.set({ user_id: e.target.value })}>
            <option value="">All employees</option>
            {employees.data?.map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}
          </Select>
        </Field>
        <Field label="Sort by">
          <Select value={sort} onChange={(e) => lp.set({ sort: e.target.value === "-updated" ? "" : e.target.value })}>
            {PLAN_SORTS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </Select>
        </Field>
      </Card>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-3">
        <div className="space-y-4 xl:col-span-2">
          {plans.isLoading ? <Card><Loading /></Card> : plans.error ? <ErrorBox error={plans.error} /> :
            !items.length ? (
              <Card><EmptyState icon={<GraduationCap />} title={status === "recommended" ? "No plans awaiting approval" : "No development plans"}
                description={status === "recommended" ? "Plans recommended after approved monthly reviews appear here for your approval." : "Create a plan for an employee, or start from the gap-based suggestions."}
                action={<Button onClick={() => setNewPlan(true)}><Plus className="h-4 w-4" />New plan</Button>} /></Card>
            ) : items.map((p) => <PlanCard key={p.id} plan={p} onAdd={() => setAddTo({ plan: p })} />)}
          {plans.data && (
            <Card><DataPagination {...lp.pager(plans.data.total)} noun="plans" /></Card>
          )}
        </div>
        <Suggestions userId={userId} plans={items} onPrefill={(plan, prefill) => setAddTo({ plan, prefill })} />
      </div>

      {newPlan && <PlanDialog defaultUser={userId} onClose={() => setNewPlan(false)} />}
      {addTo && <ActivityDialog plan={addTo.plan} prefill={addTo.prefill} onClose={() => setAddTo(null)} />}
    </div>
  );
}

function PlanCard({ plan, onAdd }: { plan: any; onAdd: () => void }) {
  const edit = useAction((b: any) => put(`/development/plans/${plan.id}`, b), { success: "Plan updated", invalidate: [["dev-plans"]] });
  const approve = useAction(() => post(`/development/plans/${plan.id}/approve`), {
    success: "Plan approved — the employee can now see it", invalidate: [["dev-plans"]],
  });
  const recommended = plan.status === "recommended";
  const closed = !["active", "recommended"].includes(plan.status);
  return (
    <Card hover>
      <CardHeader
        title={<span className="flex items-center gap-2">{plan.title} {recommended ? <Badge tone="amber">Awaiting approval</Badge> : <StatusBadge status={plan.status} />}</span>}
        description={<span>
          {plan.employee} · {plan.activities.length} activit{plan.activities.length === 1 ? "y" : "ies"} · overall progress {plan.progress}%
          {plan.target_date && <> · target {fmtDate(plan.target_date)}</>}
          {plan.next_assessment_date && <> · next assessment {fmtDate(plan.next_assessment_date)}</>}
          {plan.review_id && <> · <Link className="text-accent-700 hover:underline" to={`/admin/performance/reviews/${plan.review_id}`}>from monthly review</Link></>}
        </span>}
        actions={!closed && <>
          {recommended && (
            <ConfirmButton variant="primary" title="Approve recommended plan" confirmLabel="Approve plan"
              message="The plan becomes active and the employee is notified. You can still add, edit or cancel activities afterwards."
              onConfirm={() => approve.mutateAsync(undefined)}>Approve</ConfirmButton>
          )}
          <Button size="sm" variant="secondary" onClick={onAdd}><Plus className="h-3.5 w-3.5" />Add activity</Button>
          {!recommended && <ConfirmButton title="Mark plan completed" message="The plan is closed as completed. Activities keep their individual status." confirmLabel="Complete plan"
            onConfirm={() => edit.mutateAsync({ status: "completed" })}>Complete</ConfirmButton>}
          <ConfirmButton variant="danger" title="Cancel plan" confirmLabel="Cancel plan" message="The plan is closed as cancelled."
            onConfirm={() => edit.mutateAsync({ status: "cancelled" })}>Cancel</ConfirmButton>
        </>} />
      {recommended && plan.recommendation?.areas?.length > 0 && (
        <div className="mx-5 mt-3 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
          Recommended from the {plan.recommendation.period} review for: {plan.recommendation.areas.map((a: any) => a.label).join(", ")}.
          Review the activities, adjust them if needed, then approve.
        </div>
      )}
      <div className="flex items-center gap-3 px-5 pt-3">
        <div className="flex-1"><ProgressBar value={plan.progress ?? 0} /></div>
        <span className="figure w-10 text-right text-xs font-semibold text-slate-700">{plan.progress ?? 0}%</span>
      </div>
      {!plan.activities.length ? <EmptyState icon={<GraduationCap />} title="No activities yet" description="Add learning, mentoring or practice activities targeting specific skills." /> : (
        <div className="divide-y divide-slate-100">
          {plan.activities.map((a: any) => <ActivityRow key={a.id} a={a} manage invalidate={[["dev-plans"]]} />)}
        </div>
      )}
    </Card>
  );
}

function PlanDialog({ defaultUser, onClose }: { defaultUser?: string; onClose: () => void }) {
  const employees = useEmployeeOptions();
  const [userId, setUserId] = useState(defaultUser ?? "");
  const [title, setTitle] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const create = useAction((b: any) => post("/development/plans", b), { success: "Plan created", invalidate: [["dev-plans"]], onSuccess: onClose });
  const submit = () => {
    const e: Record<string, string> = {};
    if (!userId) e.user = "Choose an employee";
    if (!title.trim()) e.title = "Title is required";
    setErrors(e);
    if (!Object.keys(e).length) create.mutate({ user_id: Number(userId), title: title.trim() });
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title="New development plan"
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button loading={create.isPending} onClick={submit}>Create plan</Button></>}>
      <div className="space-y-4">
        <Field label="Employee *" error={errors.user}>
          <Select value={userId} onChange={(e) => setUserId(e.target.value)}>
            <option value="">Select…</option>
            {employees.data?.map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}
          </Select>
        </Field>
        <Field label="Title *" error={errors.title}><Input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="e.g. Q1 backend skills plan" /></Field>
      </div>
    </Dialog>
  );
}

function ActivityDialog({ plan, prefill, onClose }: { plan: any; prefill?: any; onClose: () => void }) {
  const skills = useSkills();
  const employees = useEmployeeOptions();
  const [f, setF] = useState({
    activity_type: prefill?.activity_type ?? "learning", title: prefill?.title ?? "", description: prefill?.description ?? "",
    skill_id: prefill?.skill_id ? String(prefill.skill_id) : "", current_level: prefill?.current_level ? String(prefill.current_level) : "",
    target_level: prefill?.target_level ? String(prefill.target_level) : "", mentor_id: "", due_date: "", reassessment_date: "", milestones: "",
  });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF((x) => ({ ...x, [k]: e.target.value }));
  const add = useAction((b: any) => post(`/development/plans/${plan.id}/activities`, b), {
    success: "Activity added", invalidate: [["dev-plans"]], onSuccess: onClose,
  });
  const submit = () => {
    const e: Record<string, string> = {};
    if (!f.title.trim()) e.title = "Title is required";
    if (f.current_level && f.target_level && Number(f.target_level) <= Number(f.current_level)) e.target_level = "Target should be above the current level";
    setErrors(e);
    if (Object.keys(e).length) return;
    add.mutate({
      activity_type: f.activity_type, title: f.title.trim(), description: f.description || null,
      skill_id: f.skill_id ? Number(f.skill_id) : null, current_level: f.current_level ? Number(f.current_level) : null,
      target_level: f.target_level ? Number(f.target_level) : null, mentor_id: f.mentor_id ? Number(f.mentor_id) : null,
      due_date: f.due_date || null, reassessment_date: f.reassessment_date || null,
      milestones: f.milestones.split("\n").map((m) => m.trim()).filter(Boolean),
    });
  };
  const levelOpts = [1, 2, 3, 4, 5].map((n) => <option key={n} value={n}>{n} · {PROFICIENCY[n]}</option>);
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={`Add activity — ${plan.title}`} wide description={`For ${plan.employee}. The employee is notified.`}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button loading={add.isPending} onClick={submit}>Add activity</Button></>}>
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <Field label="Type">
          <Select value={f.activity_type} onChange={set("activity_type")}>{ACTIVITY_TYPES.map((t) => <option key={t} value={t}>{titleCase(t)}</option>)}</Select>
        </Field>
        <Field label="Skill">
          <Select value={f.skill_id} onChange={set("skill_id")}>
            <option value="">None</option>
            {skills.data?.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </Select>
        </Field>
        <Field label="Title *" error={errors.title} className="md:col-span-2"><Input value={f.title} onChange={set("title")} /></Field>
        <Field label="Description" className="md:col-span-2"><Textarea value={f.description} onChange={set("description")} /></Field>
        <Field label="Current level"><Select value={f.current_level} onChange={set("current_level")}><option value="">—</option>{levelOpts}</Select></Field>
        <Field label="Target level" error={errors.target_level}><Select value={f.target_level} onChange={set("target_level")}><option value="">—</option>{levelOpts}</Select></Field>
        <Field label="Mentor">
          <Select value={f.mentor_id} onChange={set("mentor_id")}>
            <option value="">None</option>
            {employees.data?.filter((u) => u.id !== plan.user_id).map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}
          </Select>
        </Field>
        <Field label="Due date"><Input type="date" value={f.due_date} onChange={set("due_date")} /></Field>
        <Field label="Reassessment date" hint="When the skill should be re-assessed to confirm improvement"><Input type="date" value={f.reassessment_date} onChange={set("reassessment_date")} /></Field>
        <div />
        <Field label="Milestones" hint="One per line" className="md:col-span-2"><Textarea value={f.milestones} onChange={set("milestones")} placeholder={"Complete module 1\nPair on a production change\n…"} /></Field>
      </div>
    </Dialog>
  );
}

function Suggestions({ userId, plans, onPrefill }: { userId: string; plans: any[]; onPrefill: (plan: any, prefill: any) => void }) {
  const employees = useEmployeeOptions();
  const qc = useQueryClient();
  const [uid, setUid] = useState(userId);
  const effective = uid || userId;
  const [busy, setBusy] = useState<number | null>(null);
  const sug = useQuery({
    queryKey: ["dev-suggestions", effective], enabled: !!effective,
    queryFn: () => get<any[]>(`/development/suggestions/${effective}`),
  });
  const empName = employees.data?.find((u) => String(u.id) === String(effective))?.full_name ?? "employee";

  const toPrefill = (s: any) => ({
    activity_type: s.suggested_type, title: `${titleCase(s.suggested_type)}: ${s.skill}`, description: s.suggestion,
    skill_id: s.skill_id, current_level: s.current_level, target_level: s.required_level,
  });

  const addOneClick = async (s: any) => {
    setBusy(s.skill_id);
    try {
      let plan = plans.find((p) => String(p.user_id) === String(effective) && p.status === "active");
      if (!plan) {
        const all = await get<any[]>(`/development/plans${qs({ user_id: effective })}`);
        plan = all.find((p) => p.status === "active");
      }
      if (!plan) plan = await post<any>("/development/plans", { user_id: Number(effective), title: `Skill development — ${empName}` });
      const p = toPrefill(s);
      await post(`/development/plans/${plan.id}/activities`, { ...p, milestones: [] });
      toast.success(`Added to "${plan.title}"`);
      qc.invalidateQueries({ queryKey: ["dev-plans"] });
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(null);
    }
  };

  const activePlan = plans.find((p) => String(p.user_id) === String(effective) && p.status === "active");

  return (
    <Card className="self-start">
      <CardHeader title="Suggestions" description="Rule-based recommendations from current skill gaps, largest and most heavily weighted first." />
      <div className="p-4">
        <Field label="Employee">
          <Select value={effective} onChange={(e) => setUid(e.target.value)}>
            <option value="">Select…</option>
            {employees.data?.map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}
          </Select>
        </Field>
      </div>
      {!effective ? <EmptyState icon={<UserSearch />} title="Choose an employee" description="Suggestions are based on that employee's skill gaps." /> :
        sug.isLoading ? <Loading /> : sug.error ? <div className="p-4"><ErrorBox error={sug.error} /></div> :
          !sug.data?.length ? <EmptyState icon={<CheckCircle2 />} title="No skill gaps" description="This employee meets all required skill levels." /> : (
            <ul className="divide-y divide-slate-100 border-t border-slate-100">
              {sug.data.map((s) => (
                <li key={s.skill_id} className="space-y-1.5 px-4 py-3">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-medium text-slate-900">{s.skill}</span>
                    <Badge tone={s.gap >= 2 ? "red" : "amber"}>Gap {s.gap}</Badge>
                  </div>
                  <div className="text-xs text-slate-500">Current {s.current_level ?? "unrated"} → required {s.required_level} · weight {s.weight}</div>
                  <div className="text-xs text-slate-700"><Badge tone="teal">{titleCase(s.suggested_type)}</Badge> {s.suggestion}</div>
                  <div className="flex gap-2 pt-1">
                    <Button size="sm" variant="secondary" loading={busy === s.skill_id} onClick={() => addOneClick(s)}>Add as activity</Button>
                    {activePlan && <Button size="sm" variant="ghost" onClick={() => onPrefill(activePlan, toPrefill(s))}>Customise…</Button>}
                  </div>
                </li>
              ))}
            </ul>
          )}
      {effective && <p className="border-t border-slate-100 px-4 py-2 text-[11px] text-slate-500">
        {activePlan ? `Added to the active plan "${activePlan.title}".` : "No active plan yet — one will be created automatically."}
      </p>}
    </Card>
  );
}
