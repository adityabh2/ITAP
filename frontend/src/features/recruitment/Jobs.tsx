/**
 * Job openings. A job takes its department, designation and skills from the organisation's own catalogue; required
 * skills are what candidates are assessed on, preferred skills are noted. Candidates are added to a job by typing or
 * pasting "Name, e-mail" lines; adding the same people again changes nothing.
 */
import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Briefcase, ClipboardCheck, Plus, UserPlus } from "lucide-react";
import { Link } from "react-router-dom";
import { Badge, Button, Card, Dialog, EmptyState, ErrorBox, Field, Input, Loading, PageHeader, Select, Textarea } from "@/components/ui";
import { get, post, put } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { useAction, useDepartments, useDesignations, useSkills } from "@/hooks/useApi";
import { MultiPicker } from "@/components/shared/assessment";
import { InlineError } from "@/components/shared/organization";
import { parseCandidates, STAGE_LABELS, stageTone, type Job } from "./model";
import { pct } from "@/utils";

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
  const [assessing, setAssessing] = useState<Job | null>(null);
  const [results, setResults] = useState<Job | null>(null);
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
                {j.applications > 0 && <Button size="sm" variant="ghost" onClick={() => setResults(j)}>Results</Button>}
                {manage && j.status !== "closed" && j.applications > 0 && <Button size="sm" variant="secondary" onClick={() => setAssessing(j)}><ClipboardCheck className="h-3.5 w-3.5" /> Create assessment</Button>}
                {manage && <Button size="sm" variant="secondary" onClick={() => setEditing(j)}>Edit</Button>}
                {manage && j.status !== "closed" && <Button size="sm" onClick={() => setAdding(j)}><UserPlus className="h-3.5 w-3.5" /> Add candidates</Button>}
              </div>
            </Card>
          ))}
        </div>
      )}
      <JobDialog job={editing} onClose={() => setEditing(null)} />
      <AddCandidatesDialog job={adding} onClose={() => setAdding(null)} />
      <AssessmentDialog job={assessing} onClose={() => setAssessing(null)} />
      <ResultsDialog job={results} onClose={() => setResults(null)} />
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
        {(f.department_id || f.designation_id) && (
          <div className="sm:col-span-2 flex flex-wrap items-center gap-2 rounded-xl bg-accent-50/60 px-3 py-2 text-xs text-slate-700">
            <span className="flex-1">Start from the skills this department and designation already require, then adjust them for the job.</span>
            <Button size="sm" variant="secondary" loading={suggesting} onClick={suggest}>Use their skills</Button>
          </div>
        )}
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
  const [fileErr, setFileErr] = useState<string | null>(null);
  useEffect(() => { setText(""); setFileErr(null); }, [job]);
  const parsed = parseCandidates(text);
  const save = useAction((rows: any[]) => post<{ added: number; already: number }>(`/recruitment/jobs/${job?.id}/candidates`, { candidates: rows }), {
    success: (r: any) => `${r.added} added${r.already ? `, ${r.already} already on this job` : ""}`, invalidate: INV, onSuccess: onClose });
  return (
    <Dialog open={!!job} onOpenChange={(o) => !o && onClose()} title={`Add candidates · ${job?.title ?? ""}`} wide
      description="One person per line: Name, e-mail (and a phone number if you have one). Paste rows from a spreadsheet or a CSV file. People already on this job are not added twice."
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button>
        <Button disabled={!parsed.rows.length || parsed.rows.length > 500} loading={save.isPending} onClick={() => save.mutate(parsed.rows)}>Add {parsed.rows.length || ""} {parsed.rows.length === 1 ? "candidate" : "candidates"}</Button></>}>
      <div className="mb-2 flex flex-wrap items-center gap-2 text-xs text-slate-600">
        <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 font-medium text-slate-800 hover:bg-slate-50">
          Choose a CSV file
          <input type="file" accept=".csv,.txt,text/csv,text/plain" className="sr-only"
            onChange={async (e) => { const file = e.target.files?.[0]; e.target.value = ""; if (!file) return;
              if (file.size > 1_000_000) return setFileErr("That file is larger than 1 MB. Split it and import it in parts.");
              setFileErr(null); setText(await file.text()); }} />
        </label>
        <span>or type / paste below. Columns: name, e-mail, phone (optional).</span>
      </div>
      {fileErr && <InlineError error={fileErr} />}
      <Textarea rows={8} value={text} onChange={(e) => setText(e.target.value)} placeholder={"Asha Rao, asha@example.org\nBen Ortiz, ben@example.org, 555-0101"} aria-label="Candidates" autoFocus />
      {parsed.rows.length > 0 && (
        <div className="mt-2 max-h-40 overflow-y-auto rounded-xl border border-slate-200">
          <table className="w-full text-xs"><thead><tr className="bg-slate-50 text-left text-slate-500"><th className="px-3 py-1.5 font-medium">Name</th><th className="px-3 py-1.5 font-medium">E-mail</th><th className="px-3 py-1.5 font-medium">Phone</th></tr></thead>
            <tbody className="divide-y divide-slate-100">{parsed.rows.slice(0, 50).map((r) => <tr key={r.email}><td className="px-3 py-1">{r.full_name}</td><td className="px-3 py-1">{r.email}</td><td className="px-3 py-1">{r.phone ?? "—"}</td></tr>)}</tbody></table>
          {parsed.rows.length > 50 && <p className="px-3 py-1 text-xs text-slate-500">and {parsed.rows.length - 50} more</p>}
        </div>
      )}
      <p className="mt-2 text-xs text-slate-500">{parsed.rows.length} {parsed.rows.length === 1 ? "person" : "people"} ready to add.
        {parsed.rows.length > 500 && <span className="text-red-600"> At most 500 at a time: import the rest in a second go.</span>}
        {parsed.bad.length > 0 && <span className="text-amber-700"> {parsed.bad.length} {parsed.bad.length === 1 ? "line has" : "lines have"} no e-mail address and will be skipped: {parsed.bad.slice(0, 3).join(" · ")}</span>}</p>
      <InlineError error={save.error} />
    </Dialog>
  );
}

/** One assessment for every applicant of the job who has none yet. The job's required skills define the paper. */
function AssessmentDialog({ job, onClose }: { job: Job | null; onClose: () => void }) {
  const required = job?.skills.filter((s) => s.importance === "required") ?? [];
  const [f, setF] = useState({ name: "", question_count: "20", duration_minutes: "30", window_hours: "48", mode: "proctored", unique: true });
  const [done, setDone] = useState<any | null>(null);
  useEffect(() => {
    setDone(null);
    setF({ name: job ? `${job.title} assessment` : "", question_count: String(Math.max(20, required.length)), duration_minutes: "30", window_hours: "48", mode: "proctored", unique: true });
  }, [job]);  // eslint-disable-line react-hooks/exhaustive-deps
  const save = useAction((body: any) => post<any>(`/recruitment/jobs/${job?.id}/assessment`, body), {
    success: (r: any) => `Assessment created for ${r.candidates} ${r.candidates === 1 ? "candidate" : "candidates"}`,
    invalidate: [...INV, ["assessments"], ["instances"]], onSuccess: (r: any) => setDone(r) });
  const submit = () => save.mutate({ name: f.name.trim(), question_count: Number(f.question_count), duration_minutes: Number(f.duration_minutes),
    window_hours: Number(f.window_hours), mode: f.mode, unique_papers: f.unique });
  const set = (k: "name" | "question_count" | "duration_minutes" | "window_hours" | "mode") => (e: { target: { value: string } }) => setF((x) => ({ ...x, [k]: e.target.value }));
  return (
    <Dialog open={!!job} onOpenChange={(o) => !o && onClose()} title={`Recruitment assessment · ${job?.title ?? ""}`} wide
      description="One assessment for every applicant of this job who does not have one yet. Everyone is assessed on the same required skills, with the same number of questions, marks and time."
      footer={done ? <Button onClick={onClose}>Done</Button> : <><Button variant="secondary" onClick={onClose}>Cancel</Button>
        <Button onClick={submit} loading={save.isPending} disabled={!f.name.trim() || !required.length}>Create and invite</Button></>}>
      {done ? (
        <div className="space-y-3 text-sm">
          <p className="font-medium text-slate-900">{done.candidates} {done.candidates === 1 ? "candidate is" : "candidates are"} invited to one assessment of {done.questions} questions.</p>
          <div className="flex flex-wrap gap-1.5">{done.blueprint.map((b: any) => <Badge key={b.skill} tone="blue">{b.skill}: {b.count}</Badge>)}</div>
          {done.skipped?.length > 0 && <p className="text-amber-700">Left out: {done.skipped.map((x: any) => `${x.candidate} (${x.reason})`).join(", ")}.</p>}
          <p className="text-slate-600">Each candidate has a personal link. If e-mail delivery is not set up, open Candidates and use “Copy link” to send it yourself.</p>
          <Button variant="secondary" asChild><Link to={`/admin/instances/${done.instance_id}`}>Open the assessment's monitoring page</Link></Button>
        </div>
      ) : (
        <>
          <div className="mb-3">
            <div className="label">Assessed on (the job's required skills)</div>
            <div className="flex flex-wrap gap-1.5">
              {required.length ? required.map((s) => <Badge key={s.skill_id} tone="blue">{s.skill}</Badge>)
                : <span className="text-sm text-amber-700">This job has no required skills. Edit the job opening first.</span>}
            </div>
          </div>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Field label="Assessment name" className="sm:col-span-2"><Input value={f.name} onChange={set("name")} /></Field>
            <Field label="Questions per candidate"><Input type="number" min={Math.max(1, required.length)} max={100} value={f.question_count} onChange={set("question_count")} /></Field>
            <Field label="Time allowed (minutes)"><Input type="number" min={1} value={f.duration_minutes} onChange={set("duration_minutes")} /></Field>
            <Field label="Stays open for (hours)" hint="Opens now. Candidates can start any time while it is open."><Input type="number" min={1} value={f.window_hours} onChange={set("window_hours")} /></Field>
            <Field label="Mode"><Select value={f.mode} onChange={set("mode")}><option value="proctored">Proctored (camera and microphone)</option><option value="normal">Normal (no camera)</option></Select></Field>
          </div>
          <label className="mt-3 flex cursor-pointer items-center gap-2 text-sm text-slate-700">
            <input type="checkbox" className="h-4 w-4 accent-[var(--brand)]" checked={f.unique} onChange={(e) => setF((x) => ({ ...x, unique: e.target.checked }))} />
            A different paper for each candidate (same skills and question count; no question shared)
          </label>
          <InlineError error={save.error} />
        </>
      )}
    </Dialog>
  );
}

/** Applicants of one job side by side, best result first. Comparing is for people to decide; nothing is automatic. */
function ResultsDialog({ job, onClose }: { job: Job | null; onClose: () => void }) {
  const q = useQuery({ queryKey: ["recruitment", "results", job?.id], queryFn: () => get<any>(`/recruitment/jobs/${job?.id}/results`), enabled: !!job });
  const rows: any[] = q.data?.candidates ?? [];
  const skills: string[] = Array.from(new Set(rows.flatMap((r) => r.skills.map((s: any) => s.skill))));
  return (
    <Dialog open={!!job} onOpenChange={(o) => !o && onClose()} title={`Results · ${job?.title ?? ""}`} wide
      description="Every applicant of this job on the same assessment, best first. Scores inform a decision; they do not make it."
      footer={<Button variant="secondary" onClick={onClose}>Close</Button>}>
      {q.isLoading ? <Loading /> : q.error ? <ErrorBox error={q.error} /> : !rows.length ? <EmptyState title="No applicants yet" description="Add candidates to this job first." /> : (
        <div className="overflow-x-auto rounded-xl border border-slate-200">
          <table className="w-full text-sm">
            <thead><tr className="bg-slate-50 text-left text-xs text-slate-500">
              <th className="px-3 py-2 font-medium">Candidate</th><th className="px-3 py-2 font-medium">Stage</th><th className="px-3 py-2 text-right font-medium">Score</th>
              {skills.map((s) => <th key={s} className="px-3 py-2 text-right font-medium">{s}</th>)}</tr></thead>
            <tbody className="divide-y divide-slate-100">
              {rows.map((r) => (
                <tr key={r.application_id}>
                  <td className="px-3 py-2"><div className="font-medium text-slate-900">{r.candidate}</div><div className="text-xs text-slate-500">{r.email}</div></td>
                  <td className="px-3 py-2"><Badge tone={stageTone(r.stage)}>{STAGE_LABELS[r.stage] ?? r.stage}</Badge></td>
                  <td className="figure px-3 py-2 text-right font-semibold text-slate-900">{r.percentage == null ? "—" : pct(r.percentage)}</td>
                  {skills.map((s) => { const v = r.skills.find((x: any) => x.skill === s); return <td key={s} className="figure px-3 py-2 text-right text-slate-700">{v?.percent == null ? "—" : pct(v.percent)}</td>; })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Dialog>
  );
}
