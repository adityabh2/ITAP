/**
 * Recruitment assessment, step by step: job, candidates, skills from their resumes, questions, schedule, preview, publish.
 * Everything shown is worked out by the server's preview, which saves and sends nothing. Only the last button does.
 */
import { useEffect, useMemo, useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, Briefcase, Send } from "lucide-react";
import { Link, useSearchParams } from "react-router-dom";
import { Badge, Button, Card, ChoiceCard, ChoiceGroup, EmptyState, ErrorBox, Field, Input, Loading } from "@/components/ui";
import { FlowSteps } from "@/components/shared/FlowSteps";
import { InlineError } from "@/components/shared/organization";
import { useAuth } from "@/contexts/AuthContext";
import { useAction } from "@/hooks/useApi";
import { useDebouncedValue } from "@/hooks/useDebounce";
import { get, post } from "@/services/api-client";
import { cn, fmtDateTime, newRequestKey } from "@/utils";
import { Created, LeftOut, Plan, Tick } from "./AssessmentParts";
import { RECRUITMENT_KEYS, type AssessmentPreview, type CreatedAssessment, type Job } from "./model";

export const FLOW = ["Select job", "Select candidates", "Resume skills", "Questions", "Schedule", "Preview", "Publish"] as const;
const LEFT_OUT = [["invited", "Invited before"], ["assessed", "Already assessed"], ["excluded", "Excluded"], ["invalid", "Cannot be invited"]] as const;
type SkillRow = { skill_id: number; skill: string; importance: "required" | "preferred" | null; resumes: number };
type Form = { name: string; questions: string; minutes: string; hours: string; opens: string; proctored: boolean; unique: boolean; release: boolean };
const DEFAULTS: Form = { name: "", questions: "20", minutes: "30", hours: "48", opens: "", proctored: true, unique: true, release: false };

/** What stops a person from leaving a step, in words; null when it is complete. */
export function problem(step: number, x: { job: Job | null; chosen: number; form: Form; skills: number }): string | null {
  const n = (v: string, min: number, max: number) => /^\d+$/.test(v.trim()) && Number(v) >= min && Number(v) <= max;
  if (step === 0) return !x.job ? "Choose a job" : !x.job.skills.some((s) => s.importance === "required") ? "This job has no required skills yet. Edit the job and choose what candidates are tested on." : null;
  if (step === 1) return x.chosen ? null : "Choose at least one candidate";
  if (step === 3) return !n(x.form.questions, 1, 100) ? "Questions must be a number from 1 to 100" : Number(x.form.questions) < x.skills ? `Use at least ${x.skills} questions: one for each skill` : null;
  if (step === 4) return !n(x.form.minutes, 1, 600) ? "Time allowed must be a number of minutes" : !n(x.form.hours, 1, 2160) ? "Say for how many hours it stays open" : x.form.opens && new Date(x.form.opens) < new Date() ? "The opening time has passed" : null;
  return null;
}

export default function AssessmentBuilder() {
  const { can } = useAuth();
  const [params, setParams] = useSearchParams();
  const jobs = useQuery({ queryKey: ["recruitment", "jobs", ""], queryFn: () => get<Job[]>("/recruitment/jobs") });
  const jobId = Number(params.get("job")) || null;
  const job = jobs.data?.find((j) => j.id === jobId) ?? null;
  const [step, setStep] = useState(jobId ? 1 : 0);
  const [reached, setReached] = useState(step);
  const [back, setBack] = useState(false);
  const [form, setForm] = useState<Form>(DEFAULTS);
  const [left, setLeft] = useState<Set<number>>(new Set());  // candidates taken out by hand; everyone eligible is in
  const [extra, setExtra] = useState<number[]>([]);
  const [find, setFind] = useState("");
  const [tried, setTried] = useState(false);
  const [done, setDone] = useState<CreatedAssessment | null>(null);
  const [key, setKey] = useState(newRequestKey);
  const url = `/recruitment/jobs/${jobId}/assessment`;

  const body = useMemo(() => ({ name: form.name.trim() || `${job?.title ?? "Job"} assessment`, question_count: Number(form.questions), duration_minutes: Number(form.minutes), window_hours: Number(form.hours),
    opens_at: form.opens || null, mode: form.proctored ? "proctored" : "normal", unique_papers: form.unique, release_results: form.release, extra_skill_ids: extra }), [form, extra, job?.title]);
  // Who can be invited does not depend on the settings, so it is asked with the plain defaults.
  const people = useQuery({ queryKey: ["recruitment", "eligible", jobId], enabled: !!job && !problem(0, { job, chosen: 0, form, skills: 0 }), staleTime: 0,
    queryFn: () => post<AssessmentPreview>(`${url}/preview`, { name: "Preview", question_count: Math.max(20, job!.skills.length), mode: "proctored", unique_papers: false }) });
  const eligible = people.data?.eligible ?? [];
  const chosen = eligible.filter((p) => !left.has(p.application_id)).map((p) => p.application_id);
  const skills = useQuery({ queryKey: ["recruitment", "job-skills", jobId, chosen], enabled: !!job && step >= 2 && chosen.length > 0, placeholderData: keepPreviousData,
    queryFn: () => post<{ resumes: number; skills: SkillRow[] }>(`/recruitment/jobs/${jobId}/resume-skills`, { application_ids: chosen }) });
  const required = job?.skills.filter((s) => s.importance === "required").length ?? 0;
  const state = { job, chosen: chosen.length, form, skills: required + extra.length };
  const complete = [0, 1, 3, 4].every((s) => !problem(s, state));
  const asked = useDebouncedValue(JSON.stringify({ ...body, application_ids: chosen }), 400);
  const plan = useQuery({ queryKey: ["recruitment", "plan", jobId, asked], enabled: step >= 3 && !done && complete, placeholderData: keepPreviousData, staleTime: 0, retry: false,
    queryFn: () => post<AssessmentPreview>(`${url}/preview`, JSON.parse(asked)) });
  const fresh = !plan.isFetching && asked === JSON.stringify({ ...body, application_ids: chosen });
  const save = useAction(() => post<CreatedAssessment>(url, { ...body, application_ids: chosen, request_key: key }), { invalidate: [...RECRUITMENT_KEYS, ["assessments"], ["instances"]], onSuccess: setDone });
  // A changed request is a new request; the same one pressed twice is made once.
  useEffect(() => { setKey(newRequestKey()); }, [asked]);

  const go = (to: number) => { setBack(to < step); setTried(false); setStep(to); setReached((r) => Math.max(r, to)); };
  const wrong = problem(step, state);
  const next = () => (wrong ? setTried(true) : go(step + 1));
  const pick = (id: number) => { if (id !== jobId) { setLeft(new Set()); setExtra([]); setReached(1); } setParams({ job: String(id) }, { replace: true }); };
  const restart = () => { setDone(null); setForm(DEFAULTS); setLeft(new Set()); setExtra([]); setParams({}, { replace: true }); setBack(true); setStep(0); setReached(0); };
  const text = (k: "name" | "questions" | "minutes" | "hours" | "opens") => ({ value: form[k], onChange: (e: { target: { value: string } }) => setForm((x) => ({ ...x, [k]: e.target.value })) });

  if (!can("recruitment.manage")) return <Card><EmptyState title="You cannot create assessments" description="This needs the recruitment management permission." /></Card>;
  if (jobs.isLoading) return <Loading />;
  if (jobs.error) return <ErrorBox error={jobs.error} onRetry={() => jobs.refetch()} />;
  const open = (jobs.data ?? []).filter((j) => j.status !== "closed");
  if (!open.length) return <Card><EmptyState icon={<Briefcase />} title="Start with a job" description="An assessment tests the skills a job needs. Create the job, add resumes or candidates, then come back." action={<Button asChild><Link to="/admin/recruitment/jobs">Go to Jobs</Link></Button>} /></Card>;
  if (done) return <Card className="mx-auto max-w-3xl p-6"><h2 className="mb-4 text-lg font-semibold text-slate-900">{done.status === "queued" ? "Being prepared" : "Published"}</h2><Created done={done} />
    <div className="mt-6 flex flex-wrap justify-end gap-2"><Button variant="secondary" onClick={restart}>Create another</Button><Button asChild><Link to="/admin/recruitment/exams">Follow progress</Link></Button></div></Card>;

  const shown = eligible.filter((p) => `${p.candidate} ${p.email}`.toLowerCase().includes(find.trim().toLowerCase()));
  const ready = plan.data && fresh ? (plan.data.ok ? <p className="text-sm text-emerald-700">There are enough approved questions for {chosen.length} {chosen.length === 1 ? "candidate" : "candidates"}.</p> : <Plan plan={plan.data} canGenerate={can("questions.manage", "modules.manage")} />)
    : plan.error ? <ErrorBox error={plan.error} onRetry={() => plan.refetch()} /> : complete ? <p role="status" className="text-sm text-slate-500">Checking the question bank</p> : null;

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <FlowSteps steps={FLOW} current={step} reached={reached} onStep={go} />
      <Card className="overflow-hidden">
        <div key={step} className="flow-body p-6" style={{ "--from": back ? "-18px" : "18px" } as React.CSSProperties}>
          {step === 0 && <>
            <h2 id="pick-job" className="mb-4 text-lg font-semibold text-slate-900">Which job is this for?</h2>
            <ChoiceGroup labelledBy="pick-job" className="grid gap-3 sm:grid-cols-2">
              {open.map((j) => { const need = j.skills.filter((s) => s.importance === "required").map((s) => s.skill);
                return <ChoiceCard key={j.id} selected={j.id === jobId} disabled={!j.applications} onClick={() => pick(j.id)} title={j.title}>{j.applications ? `${j.applications} ${j.applications === 1 ? "candidate" : "candidates"}` : "No candidates yet"} · {need.length ? need.join(", ") : "no required skills"}</ChoiceCard>; })}
            </ChoiceGroup>
          </>}
          {step === 1 && <>
            <div className="mb-3 flex flex-wrap items-center gap-2"><h2 className="flex-1 text-lg font-semibold text-slate-900">{people.data ? `${chosen.length} of ${eligible.length} candidates chosen` : "Who is invited?"}</h2>
              <Button size="sm" variant="ghost" onClick={() => setLeft(new Set())}>Choose all</Button><Button size="sm" variant="ghost" onClick={() => setLeft(new Set(eligible.map((p) => p.application_id)))}>Choose none</Button></div>
            {people.isLoading ? <Loading /> : people.error ? <ErrorBox error={people.error} onRetry={() => people.refetch()} /> : !job || !people.data ? <p className="text-sm text-amber-700">{problem(0, state)}</p> : (
              <div className="space-y-3">
                {eligible.length > 8 && <Input value={find} onChange={(e) => setFind(e.target.value)} placeholder="Search a name or e-mail" aria-label="Search eligible candidates" />}
                {eligible.length ? <ul className="max-h-80 divide-y divide-slate-100 overflow-y-auto rounded-xl border border-slate-200">{shown.slice(0, 300).map((p) => (
                  <li key={p.application_id}><label className="flex cursor-pointer items-center gap-3 px-4 py-2.5 transition-colors hover:bg-slate-50">
                    <input type="checkbox" className="h-4 w-4 accent-[var(--brand)]" checked={!left.has(p.application_id)} aria-label={`Invite ${p.candidate}`}
                      onChange={(e) => setLeft((x) => { const n = new Set(x); if (e.target.checked) n.delete(p.application_id); else n.add(p.application_id); return n; })} />
                    <span className="min-w-0 flex-1 truncate text-sm text-slate-800">{p.candidate}</span><span className="truncate text-xs text-slate-500">{p.email}</span></label></li>))}
                  {shown.length > 300 && <li className="px-4 py-2 text-xs text-slate-500">and {shown.length - 300} more; search to find someone</li>}</ul>
                  : <p className="text-sm text-amber-700">Nobody on this job can be invited now. The reasons are below.</p>}
                {LEFT_OUT.map(([k, label]) => <LeftOut key={k} label={label} people={people.data![k]} />)}
              </div>)}
          </>}
          {step === 2 && <>
            <h2 className="text-lg font-semibold text-slate-900">What should be tested?</h2>
            <p className="mb-4 mt-1 text-sm text-slate-600">The job's required skills are always tested. Add others if you want; every candidate then gets them, whether or not their resume mentions them.</p>
            {skills.isLoading ? <Loading /> : skills.error ? <ErrorBox error={skills.error} onRetry={() => skills.refetch()} /> : (
              <ul className="max-h-96 divide-y divide-slate-100 overflow-y-auto rounded-xl border border-slate-200">{(skills.data?.skills ?? []).map((s) => { const must = s.importance === "required", on = must || extra.includes(s.skill_id);
                return <li key={s.skill_id}><label className={cn("flex items-center gap-3 px-4 py-2.5", !must && "cursor-pointer transition-colors hover:bg-slate-50")}>
                  <input type="checkbox" className="h-4 w-4 accent-[var(--brand)]" aria-label={`Test ${s.skill}`} checked={on} disabled={must || (!on && extra.length >= 20)} onChange={(e) => setExtra((x) => (e.target.checked ? [...x, s.skill_id] : x.filter((i) => i !== s.skill_id)))} />
                  <span className="flex-1 text-sm font-medium text-slate-900">{s.skill}</span>{s.importance && <Badge tone={must ? "blue" : "slate"}>{must ? "Required" : "Preferred"}</Badge>}
                  <span className="w-36 text-right text-xs text-slate-500">{skills.data!.resumes ? `in ${s.resumes} of ${skills.data!.resumes} resumes` : "no resumes read"}</span></label></li>; })}</ul>)}
          </>}
          {step === 3 && <>
            <h2 className="mb-4 text-lg font-semibold text-slate-900">Questions</h2>
            <div className="grid gap-4 sm:grid-cols-3">
              <Field label="Assessment name" className="sm:col-span-2"><Input {...text("name")} placeholder={`${job?.title ?? ""} assessment`} /></Field>
              <Field label="Questions for each candidate"><Input inputMode="numeric" {...text("questions")} /></Field>
            </div>
            <div className="mb-5 mt-4 space-y-2 text-sm text-slate-700"><Tick checked={form.unique} onChange={(e) => setForm((x) => ({ ...x, unique: e.target.checked }))}>Never give the same question to two candidates</Tick></div>
            {ready}
          </>}
          {step === 4 && <>
            <h2 className="mb-4 text-lg font-semibold text-slate-900">When and how</h2>
            <div className="grid gap-4 sm:grid-cols-3">
              <Field label="Opens" hint="Empty: as soon as you publish"><Input type="datetime-local" {...text("opens")} /></Field>
              <Field label="Stays open for (hours)" hint="Candidates start when it suits them"><Input inputMode="numeric" {...text("hours")} /></Field>
              <Field label="Time allowed (minutes)"><Input inputMode="numeric" {...text("minutes")} /></Field>
            </div>
            <ChoiceGroup label="Supervision" className="mt-5 grid gap-3 sm:grid-cols-2">
              <ChoiceCard selected={form.proctored} onClick={() => setForm((x) => ({ ...x, proctored: true }))} title="Proctored">Camera and microphone are checked before the start and stay on. Candidates give their consent first.</ChoiceCard>
              <ChoiceCard selected={!form.proctored} onClick={() => setForm((x) => ({ ...x, proctored: false }))} title="Normal">No camera, no microphone. Candidates are never asked for them.</ChoiceCard>
            </ChoiceGroup>
            <div className="mt-5 text-sm text-slate-700"><Tick checked={form.release} onChange={(e) => setForm((x) => ({ ...x, release: e.target.checked }))}>Show each candidate their own percentage once it is marked, never the answers</Tick></div>
          </>}
          {step === 5 && <><h2 className="mb-4 text-lg font-semibold text-slate-900">{body.name}</h2>{plan.data && fresh ? <Plan plan={plan.data} canGenerate={can("questions.manage", "modules.manage")} /> : ready}</>}
          {step === 6 && <>
            <h2 className="text-lg font-semibold text-slate-900">Ready to publish?</h2>
            {plan.data && <p className="mt-2 max-w-prose text-sm text-slate-700">{chosen.length} {chosen.length === 1 ? "candidate gets" : "candidates get"} “{body.name}” for {job?.title}. It opens {form.opens ? fmtDateTime(plan.data.opens_at) : "now"} and closes {fmtDateTime(plan.data.closes_at)}. {plan.data.email_ready ? "Everyone is e-mailed their own username and password." : "E-mail is not set up, so you will see the sign-in details once and pass them on yourself."}</p>}
            {plan.data && !plan.data.ok && <div className="mt-4">{ready}</div>}
          </>}
          {tried && wrong && <p role="alert" className="mt-4 text-sm font-medium text-red-700">{wrong}</p>}
          <InlineError error={save.error} />
        </div>
        <footer className="flex items-center gap-2 border-t border-slate-100 px-6 py-4">
          {step > 0 && <Button variant="secondary" onClick={() => go(step - 1)}><ArrowLeft className="h-4 w-4" /> Back</Button>}
          <span className="flex-1" />
          {step < 6 ? <Button onClick={next} disabled={(step === 5 && !(plan.data?.ok && fresh)) || (step === 1 && people.isLoading)}>Continue <ArrowRight className="h-4 w-4" /></Button>
            : <Button loading={save.isPending} disabled={!plan.data?.ok || !fresh || !complete} onClick={() => save.mutate(undefined)}><Send className="h-4 w-4" /> Publish and invite {chosen.length}</Button>}
        </footer>
      </Card>
    </div>
  );
}
