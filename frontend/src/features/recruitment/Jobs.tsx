/**
 * Job openings. A job takes its department, designation and skills from the organisation's own catalogue; required
 * skills are what candidates are assessed on, preferred skills are noted. Candidates are added to a job by typing or
 * pasting "Name, e-mail" lines; adding the same people again changes nothing.
 */
import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Briefcase, Plus, UserPlus } from "lucide-react";
import { Link } from "react-router-dom";
import { Badge, Button, Card, Dialog, EmptyState, ErrorBox, Field, Input, Loading, PageHeader, Select, Textarea } from "@/components/ui";
import { get, post, put } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { useAction, useDepartments, useDesignations, useSkills } from "@/hooks/useApi";
import { MultiPicker } from "@/components/shared/assessment";
import { InlineError } from "@/components/shared/organization";
import { parseCandidates, type Job } from "./model";

const INV = [["recruitment"]];
const blank = { title: "", department_id: "", designation_id: "", description: "", location: "", experience: "", employment_type: "", openings: "1", closes_on: "", status: "open" };

export default function Jobs() {
  const { can } = useAuth();
  const manage = can("recruitment.manage");
  const [status, setStatus] = useState("");
  const [search, setSearch] = useState("");
  const q = useQuery({ queryKey: ["recruitment", "jobs", status], queryFn: () => get<Job[]>(`/recruitment/jobs${status ? `?status=${status}` : ""}`) });
  const [editing, setEditing] = useState<Job | "new" | null>(null);
  const [adding, setAdding] = useState<Job | null>(null);
  const jobs = (q.data ?? []).filter((j) => !search.trim() || j.title.toLowerCase().includes(search.trim().toLowerCase()));
  return (
    <div>
      <PageHeader title="Job openings" description="Create a vacancy, choose the skills it needs and add the people who applied."
        actions={manage && <Button onClick={() => setEditing("new")}><Plus className="h-4 w-4" /> New job opening</Button>} />
      <div className="mb-4 grid grid-cols-1 gap-2 sm:grid-cols-4">
        <Input className="sm:col-span-3" value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search job titles" aria-label="Search jobs" />
        <Select value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Status">
          <option value="">Any status</option><option value="open">Open</option><option value="draft">Draft</option><option value="closed">Closed</option>
        </Select>
      </div>
      {q.isLoading ? <Loading /> : q.error ? <ErrorBox error={q.error} onRetry={() => q.refetch()} /> : !jobs.length ? (
        <Card><EmptyState icon={<Briefcase />} title="No job openings" description="Create a job opening, pick its required skills from your skill catalogue, then add candidates."
          action={manage ? <Button onClick={() => setEditing("new")}><Plus className="h-4 w-4" /> New job opening</Button> : undefined} /></Card>
      ) : (
        <div className="rise-in grid grid-cols-1 gap-4 lg:grid-cols-2">
          {jobs.map((j) => (
            <Card key={j.id} className="p-5">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="min-w-0">
                  <h2 className="truncate font-display text-base font-semibold text-slate-900">{j.title}</h2>
                  <p className="mt-0.5 text-xs text-slate-500">{[j.department, j.designation, j.location, j.employment_type].filter(Boolean).join(" · ") || "No department set"}</p>
                </div>
                <Badge tone={j.status === "open" ? "green" : j.status === "draft" ? "amber" : "slate"}>{j.status === "open" ? "Open" : j.status === "draft" ? "Draft" : "Closed"}</Badge>
              </div>
              <div className="mt-3 flex flex-wrap gap-1.5">
                {j.skills.length ? j.skills.map((s) => <Badge key={s.skill_id} tone={s.importance === "required" ? "blue" : "slate"}>{s.skill}{s.importance === "preferred" ? " · preferred" : ""}</Badge>)
                  : <span className="text-xs text-amber-700">No skills chosen yet: an assessment needs required skills.</span>}
              </div>
              <div className="mt-4 flex flex-wrap items-center gap-2">
                <span className="meta-chip"><b>{j.applications}</b> {j.applications === 1 ? "candidate" : "candidates"}</span>
                <span className="meta-chip"><b>{j.openings}</b> {j.openings === 1 ? "opening" : "openings"}</span>
                {j.closes_on && <span className="meta-chip">Closes {j.closes_on}</span>}
                <span className="flex-1" />
                <Button size="sm" variant="ghost" asChild><Link to={`/admin/recruitment/candidates?job_id=${j.id}`}>Candidates</Link></Button>
                {manage && <Button size="sm" variant="secondary" onClick={() => setEditing(j)}>Edit</Button>}
                {manage && j.status !== "closed" && <Button size="sm" onClick={() => setAdding(j)}><UserPlus className="h-3.5 w-3.5" /> Add candidates</Button>}
              </div>
            </Card>
          ))}
        </div>
      )}
      <JobDialog job={editing} onClose={() => setEditing(null)} />
      <AddCandidatesDialog job={adding} onClose={() => setAdding(null)} />
    </div>
  );
}

function JobDialog({ job, onClose }: { job: Job | "new" | null; onClose: () => void }) {
  const depts = useDepartments();
  const desigs = useDesignations();
  const skills = useSkills();
  const [f, setF] = useState({ ...blank });
  const [required, setRequired] = useState<number[]>([]);
  const [preferred, setPreferred] = useState<number[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const existing = job && job !== "new" ? job : null;
  useEffect(() => {
    setErr(null);
    if (existing) {
      setF({ title: existing.title, department_id: String(existing.department_id ?? ""), designation_id: String(existing.designation_id ?? ""),
        description: existing.description ?? "", location: existing.location ?? "", experience: existing.experience ?? "",
        employment_type: existing.employment_type ?? "", openings: String(existing.openings), closes_on: existing.closes_on ?? "", status: existing.status });
      setRequired(existing.skills.filter((s) => s.importance === "required").map((s) => s.skill_id));
      setPreferred(existing.skills.filter((s) => s.importance === "preferred").map((s) => s.skill_id));
    } else { setF({ ...blank }); setRequired([]); setPreferred([]); }
  }, [job]);  // eslint-disable-line react-hooks/exhaustive-deps
  const save = useAction((body: any) => (existing ? put(`/recruitment/jobs/${existing.id}`, body) : post("/recruitment/jobs", body)), {
    success: existing ? "Job opening saved" : "Job opening created", invalidate: INV, onSuccess: onClose });
  const all: any[] = Array.isArray(skills.data) ? skills.data : (skills.data as any)?.items ?? [];
  const submit = () => {
    if (!f.title.trim()) return setErr("Give the job a title");
    if (!(Number(f.openings) >= 1)) return setErr("The number of openings must be at least 1");
    setErr(null);
    save.mutate({ title: f.title.trim(), department_id: f.department_id ? Number(f.department_id) : null,
      designation_id: f.designation_id ? Number(f.designation_id) : null, description: f.description || null, location: f.location || null,
      experience: f.experience || null, employment_type: f.employment_type || null, openings: Number(f.openings), closes_on: f.closes_on || null,
      status: f.status, skills: [...required.map((id) => ({ skill_id: id, importance: "required" })),
        ...preferred.filter((id) => !required.includes(id)).map((id) => ({ skill_id: id, importance: "preferred" }))] });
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
        <div className="sm:col-span-2"><div className="label">Required skills</div>
          <MultiPicker loading={skills.isLoading} error={skills.error} items={all} value={required} onChange={setRequired} getLabel={(s: any) => s.name} placeholder="Search the skill catalogue…" /></div>
        <div className="sm:col-span-2"><div className="label">Preferred skills <span className="font-normal normal-case text-slate-400">(optional)</span></div>
          <MultiPicker loading={skills.isLoading} error={skills.error} items={all.filter((s) => !required.includes(s.id))} value={preferred} onChange={setPreferred} getLabel={(s: any) => s.name} placeholder="Nice to have…" /></div>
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

function AddCandidatesDialog({ job, onClose }: { job: Job | null; onClose: () => void }) {
  const [text, setText] = useState("");
  useEffect(() => setText(""), [job]);
  const parsed = parseCandidates(text);
  const save = useAction((rows: any[]) => post<{ added: number; already: number }>(`/recruitment/jobs/${job?.id}/candidates`, { candidates: rows }), {
    success: (r: any) => `${r.added} added${r.already ? `, ${r.already} already on this job` : ""}`, invalidate: INV, onSuccess: onClose });
  return (
    <Dialog open={!!job} onOpenChange={(o) => !o && onClose()} title={`Add candidates · ${job?.title ?? ""}`} wide
      description="One person per line: Name, e-mail (and a phone number if you have one). Paste rows from a spreadsheet or a CSV file. People already on this job are not added twice."
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button>
        <Button disabled={!parsed.rows.length} loading={save.isPending} onClick={() => save.mutate(parsed.rows)}>Add {parsed.rows.length || ""} {parsed.rows.length === 1 ? "candidate" : "candidates"}</Button></>}>
      <Textarea rows={8} value={text} onChange={(e) => setText(e.target.value)} placeholder={"Asha Rao, asha@example.org\nBen Ortiz, ben@example.org, 555-0101"} aria-label="Candidates" autoFocus />
      <p className="mt-2 text-xs text-slate-500">{parsed.rows.length} {parsed.rows.length === 1 ? "person" : "people"} ready to add.
        {parsed.bad.length > 0 && <span className="text-amber-700"> {parsed.bad.length} {parsed.bad.length === 1 ? "line has" : "lines have"} no e-mail address and will be skipped: {parsed.bad.slice(0, 3).join(" · ")}</span>}</p>
      <InlineError error={save.error} />
    </Dialog>
  );
}
