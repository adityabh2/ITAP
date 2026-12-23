/** Create or edit a job opening. Its skills are picked from the catalogue, optionally starting from what the chosen
 * department and designation already require. */
import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Button, Dialog, Field, Input, Select, Textarea } from "@/components/ui";
import { get, post, put } from "@/services/api-client";
import { useAction, useDepartments, useDesignations, useSkills } from "@/hooks/useApi";
import { MultiPicker } from "@/components/shared/assessment";
import { InlineError } from "@/components/shared/organization";
import { RECRUITMENT_KEYS as INV, shares, type Job } from "./model";

const blank = { title: "", department_id: "", designation_id: "", description: "", location: "", experience: "", employment_type: "", openings: "1", closes_on: "", status: "open", hiring_manager_id: "" };

export function JobDialog({ job, onClose }: { job: Job | "new" | null; onClose: () => void }) {
  const depts = useDepartments();
  const desigs = useDesignations();
  const skills = useSkills();
  const [f, setF] = useState({ ...blank });
  const [required, setRequired] = useState<number[]>([]);
  const [preferred, setPreferred] = useState<number[]>([]);
  const [weights, setWeights] = useState<Record<number, number>>({});
  const managers = useQuery({ queryKey: ["recruitment", "hiring-managers"], enabled: !!job, queryFn: () => get<{ id: number; full_name: string; email: string }[]>("/recruitment/hiring-managers") });
  const [err, setErr] = useState<string | null>(null);
  const existing = job && job !== "new" ? job : null;
  useEffect(() => {
    setErr(null);
    if (existing) {
      setF({ title: existing.title, department_id: String(existing.department_id ?? ""), designation_id: String(existing.designation_id ?? ""),
        description: existing.description ?? "", location: existing.location ?? "", experience: existing.experience ?? "",
        employment_type: existing.employment_type ?? "", openings: String(existing.openings), closes_on: existing.closes_on ?? "", status: existing.status,
        hiring_manager_id: String(existing.hiring_manager_id ?? "") });
      setWeights(Object.fromEntries(existing.skills.map((s) => [s.skill_id, s.weight])));
      setRequired(existing.skills.filter((s) => s.importance === "required").map((s) => s.skill_id));
      setPreferred(existing.skills.filter((s) => s.importance === "preferred").map((s) => s.skill_id));
    } else { setF({ ...blank }); setRequired([]); setPreferred([]); setWeights({}); }
  }, [job]);  // eslint-disable-line react-hooks/exhaustive-deps
  const save = useAction((body: any) => (existing ? put(`/recruitment/jobs/${existing.id}`, body) : post("/recruitment/jobs", body)), {
    success: existing ? "Job opening saved" : "Job opening created", invalidate: INV, onSuccess: onClose });
  const all: any[] = Array.isArray(skills.data) ? skills.data : (skills.data as any)?.items ?? [];
  const [suggesting, setSuggesting] = useState(false);
  const suggest = async () => {
    setSuggesting(true);
    try {
      const rows = await get<{ skill_id: number }[]>(`/recruitment/skill-defaults?${[f.department_id && `department_id=${f.department_id}`, f.designation_id && `designation_id=${f.designation_id}`].filter(Boolean).join("&")}`);
      if (!rows.length) setErr("That department and designation have no required skills yet. Choose the job's skills below.");
      else { setErr(null); setRequired(Array.from(new Set([...required, ...rows.map((r) => r.skill_id)]))); }
    } catch (e) { setErr((e as Error).message); } finally { setSuggesting(false); }
  };
  const submit = () => {
    if (!f.title.trim()) return setErr("Give the job a title");
    if (!(Number(f.openings) >= 1)) return setErr("The number of openings must be at least 1");
    if ([...required, ...preferred].some((i) => weights[i] !== undefined && !(weights[i] > 0 && weights[i] <= 100))) return setErr("A skill weight must be above 0 and at most 100");
    setErr(null);
    save.mutate({ hiring_manager_id: f.hiring_manager_id ? Number(f.hiring_manager_id) : null, title: f.title.trim(), department_id: f.department_id ? Number(f.department_id) : null,
      designation_id: f.designation_id ? Number(f.designation_id) : null, description: f.description || null, location: f.location || null,
      experience: f.experience || null, employment_type: f.employment_type || null, openings: Number(f.openings), closes_on: f.closes_on || null,
      status: f.status, skills: [...required.map((id) => ({ skill_id: id, importance: "required", weight: weights[id] ?? 1 })),
        ...preferred.filter((id) => !required.includes(id)).map((id) => ({ skill_id: id, importance: "preferred", weight: weights[id] ?? 1 }))] });
  };
  const set = (k: keyof typeof blank) => (e: { target: { value: string } }) => setF((x) => ({ ...x, [k]: e.target.value }));
  return (
    <Dialog open={!!job} onOpenChange={(o) => !o && onClose()} title={existing ? `Edit · ${existing.title}` : "New job opening"} wide
      description="Required skills define what candidates are assessed on. Skills come from your skill catalogue; nothing is duplicated."
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button onClick={submit} loading={save.isPending}>{existing ? "Save" : "Create job opening"}</Button></>}>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Field label="Job title" className="sm:col-span-2"><Input value={f.title} onChange={set("title")} placeholder="e.g. DevOps Engineer" autoFocus /></Field>
        <Field label="Department"><Select value={f.department_id} onChange={set("department_id")}><option value="">Not set</option>{depts.data?.map((d: any) => <option key={d.id} value={d.id}>{d.name}</option>)}</Select></Field>
        <Field label="Designation"><Select value={f.designation_id} onChange={set("designation_id")}><option value="">Not set</option>{desigs.data?.map((d: any) => <option key={d.id} value={d.id}>{d.name}</option>)}</Select></Field>
        {(f.department_id || f.designation_id) && (
          <div className="sm:col-span-2 flex flex-wrap items-center gap-2 rounded-xl bg-accent-50/60 px-3 py-2 text-xs text-slate-700">
            <span className="flex-1">Start from the skills this department and designation already require, then adjust them for the job.</span>
            <Button size="sm" variant="secondary" loading={suggesting} onClick={suggest}>Use their skills</Button>
          </div>
        )}
        <div className="sm:col-span-2"><div className="label">Required skills</div>
          <MultiPicker loading={skills.isLoading} error={skills.error} items={all} value={required} onChange={setRequired} getLabel={(s: any) => s.name} placeholder="Search the skill catalogue…" />
          {required.length > 1 && (
            <details className="mt-2 rounded-xl border border-slate-200 px-3 py-2 text-sm" open={required.some((i) => (weights[i] ?? 1) !== 1)}>
              <summary className="cursor-pointer font-medium text-slate-700">How much each skill counts</summary>
              <p className="mt-1 text-xs text-slate-500">All count the same unless you change it. A skill with weight 2 gets about twice the questions of one with weight 1.</p>
              <ul className="mt-2 space-y-1.5">{required.map((i) => (
                <li key={i} className="flex items-center gap-3"><span className="min-w-0 flex-1 truncate">{all.find((s) => s.id === i)?.name ?? `Skill ${i}`}</span>
                  <Input className="w-24" type="number" min={0.5} max={100} step={0.5} value={weights[i] ?? 1} aria-label={`Weight of ${all.find((s) => s.id === i)?.name ?? i}`}
                    onChange={(e) => setWeights((w) => ({ ...w, [i]: Number(e.target.value) }))} /><span className="figure w-12 text-right text-xs text-slate-500">{shares(weights, required)[i]}%</span></li>))}</ul>
            </details>
          )}</div>
        <div className="sm:col-span-2"><div className="label">Preferred skills <span className="font-normal normal-case text-slate-400">(optional)</span></div>
          <MultiPicker loading={skills.isLoading} error={skills.error} items={all.filter((s) => !required.includes(s.id))} value={preferred} onChange={setPreferred} getLabel={(s: any) => s.name} placeholder="Nice to have…" /></div>
        <Field label="Hiring manager" hint="Sees this job and its candidates"><Select value={f.hiring_manager_id} onChange={set("hiring_manager_id")}><option value="">Not set</option>
          {existing?.hiring_manager_id && !managers.data?.some((m) => m.id === existing.hiring_manager_id) && <option value={existing.hiring_manager_id}>{existing.hiring_manager}</option>}
          {managers.data?.map((m) => <option key={m.id} value={m.id}>{m.full_name}</option>)}</Select></Field>
        <Field label="Location"><Input value={f.location} onChange={set("location")} /></Field>
        <Field label="Experience"><Input value={f.experience} onChange={set("experience")} placeholder="e.g. 2–4 years" /></Field>
        <Field label="Employment type"><Input value={f.employment_type} onChange={set("employment_type")} placeholder="e.g. Full time" /></Field>
        <Field label="Number of openings"><Input type="number" min={1} value={f.openings} onChange={set("openings")} /></Field>
        <Field label="Applications close on"><Input type="date" value={f.closes_on} onChange={set("closes_on")} /></Field>
        <Field label="Status"><Select value={f.status} onChange={set("status")}><option value="open">Open</option><option value="draft">Draft</option><option value="closed">Closed</option></Select></Field>
        <Field label="Job description" className="sm:col-span-2"><Textarea rows={4} value={f.description} onChange={set("description")} /></Field>
      </div>
      {err && <InlineError error={err} />}
      <InlineError error={save.error} />
    </Dialog>
  );
}
