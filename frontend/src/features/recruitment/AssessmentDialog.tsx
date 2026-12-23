/**
 * Create one assessment for a job's candidates: settings, who is invited, a preview that saves and sends nothing, and
 * then the confirmation. The job's skills and their weights define the paper; the server works everything out.
 */
import { useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, Mail, MailX } from "lucide-react";
import { Link } from "react-router-dom";
import { Badge, Button, Dialog, Field, Input, Select } from "@/components/ui";
import { post } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { useAction } from "@/hooks/useApi";
import { CampaignProgress } from "@/components/shared/CampaignProgress";
import { InlineError } from "@/components/shared/organization";
import { fmtDateTime, newRequestKey } from "@/utils";
import { CollectCredentials, CredentialList } from "./Credentials";
import { RECRUITMENT_KEYS as INV, type AssessmentPreview, type CreatedAssessment, type Job, type PreviewPerson } from "./model";

const STEPS = ["Settings", "Candidates", "Preview"] as const;
const LEFT_OUT = [["invited", "Invited before"], ["assessed", "Already assessed"], ["excluded", "Excluded"], ["invalid", "Cannot be invited"]] as const;
const fresh = (job: Job | null) => ({
  name: job ? `${job.title} assessment` : "", question_count: "20", duration_minutes: "30", window_hours: "48", opens_at: "", mode: "normal",
  unique: true, preferred: false, release: false });

export function AssessmentDialog({ job, onClose }: { job: Job | null; onClose: () => void }) {
  const { can } = useAuth();
  const required = job?.skills.filter((s) => s.importance === "required") ?? [];
  const preferred = job?.skills.filter((s) => s.importance === "preferred") ?? [];
  const [f, setF] = useState(() => fresh(job));
  const [step, setStep] = useState(0);
  const [people, setPeople] = useState<AssessmentPreview | null>(null);
  const [chosen, setChosen] = useState<number[]>([]);
  const [plan, setPlan] = useState<AssessmentPreview | null>(null);
  const [done, setDone] = useState<CreatedAssessment | null>(null);
  const [key, setKey] = useState(newRequestKey);
  const [find, setFind] = useState("");
  const body = (ids?: number[]) => ({
    name: f.name.trim(), question_count: Number(f.question_count), duration_minutes: Number(f.duration_minutes), window_hours: Number(f.window_hours),
    opens_at: f.opens_at || null, mode: f.mode, unique_papers: f.unique, include_preferred: f.preferred, release_results: f.release,
    ...(ids ? { application_ids: ids } : {}) });
  const url = `/recruitment/jobs/${job?.id}/assessment`;
  const look = useAction((ids?: number[]) => post<AssessmentPreview>(`${url}/preview`, body(ids)));
  const save = useAction((b: Record<string, unknown>) => post<CreatedAssessment>(url, b), {
    invalidate: [...INV, ["assessments"], ["instances"]], onSuccess: (r) => setDone(r) });
  useEffect(() => {
    setKey(newRequestKey()); setDone(null); setPeople(null); setPlan(null); setChosen([]); setStep(0); setF(fresh(job)); setFind("");
    look.reset(); save.reset();
  }, [job]);  // eslint-disable-line react-hooks/exhaustive-deps
  const set = (k: "name" | "question_count" | "duration_minutes" | "window_hours" | "mode" | "opens_at") => (e: { target: { value: string } }) => setF((x) => ({ ...x, [k]: e.target.value }));
  const tick = (k: "unique" | "preferred" | "release") => (e: { target: { checked: boolean } }) => setF((x) => ({ ...x, [k]: e.target.checked }));

  const next = async () => {
    try {
      if (step === 0) {
        const r = await look.mutateAsync(undefined);
        const before = people ? new Set(people.eligible.map((p) => p.application_id)) : null;
        // Coming back to change a setting keeps the earlier choice; anyone new is included.
        setChosen((old) => r.eligible.map((p) => p.application_id).filter((i) => !before?.has(i) || old.includes(i)));
        setPeople(r); setStep(1);
      } else { setPlan(await look.mutateAsync(chosen)); setStep(2); }
    } catch { /* shown below */ }
  };
  const close = () => onClose();
  const footer = done ? <Button onClick={close}>{done.status === "queued" ? "Close and keep working" : "Done"}</Button> : (
    <>
      {step > 0 ? <Button variant="secondary" onClick={() => { look.reset(); save.reset(); setStep(step - 1); }}>Back</Button> : <Button variant="secondary" onClick={close}>Cancel</Button>}
      {step < 2 ? <Button onClick={next} loading={look.isPending} disabled={!f.name.trim() || !required.length || (step === 1 && !chosen.length)}>Continue</Button>
        : <Button onClick={() => save.mutate({ ...body(chosen), request_key: key })} loading={save.isPending} disabled={!plan?.ok}>
            Create and invite {plan?.eligible.length ?? 0} {plan?.eligible.length === 1 ? "candidate" : "candidates"}</Button>}
    </>);
  const shown = (people?.eligible ?? []).filter((p) => `${p.candidate} ${p.email}`.toLowerCase().includes(find.trim().toLowerCase()));

  return (
    <Dialog open={!!job} onOpenChange={(o) => !o && close()} title={`Recruitment assessment · ${job?.title ?? ""}`} wide footer={footer}
      description={done ? undefined : `Step ${step + 1} of ${STEPS.length}: ${STEPS[step]}. Nothing is saved or sent until you confirm.`}>
      {done ? <Created done={done} /> : step === 0 ? (
        <>
          <div className="mb-3">
            <div className="label">Assessed on (the job's required skills, by weight)</div>
            <div className="flex flex-wrap gap-1.5">
              {required.length ? required.map((s) => <Badge key={s.skill_id} tone="blue">{s.skill}{s.weight !== 1 ? ` ×${s.weight}` : ""}</Badge>)
                : <span className="text-sm text-amber-700">This job has no required skills. Edit the job opening first.</span>}
              {f.preferred && preferred.map((s) => <Badge key={s.skill_id} tone="slate">{s.skill} · preferred</Badge>)}
            </div>
          </div>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Field label="Assessment name" className="sm:col-span-2"><Input value={f.name} onChange={set("name")} /></Field>
            <Field label="Questions per candidate"><Input type="number" min={1} max={100} value={f.question_count} onChange={set("question_count")} /></Field>
            <Field label="Time allowed (minutes)"><Input type="number" min={1} value={f.duration_minutes} onChange={set("duration_minutes")} /></Field>
            <Field label="Opens" hint="Leave empty to open it now"><Input type="datetime-local" value={f.opens_at} onChange={set("opens_at")} /></Field>
            <Field label="Stays open for (hours)" hint="Candidates can start any time while it is open"><Input type="number" min={1} value={f.window_hours} onChange={set("window_hours")} /></Field>
            <Field label="Mode"><Select value={f.mode} onChange={set("mode")}><option value="normal">Normal (no camera)</option><option value="proctored">Proctored (camera and microphone)</option></Select></Field>
          </div>
          <div className="mt-3 space-y-2 text-sm text-slate-700">
            <Tick checked={f.unique} onChange={tick("unique")}>Never give the same question to two candidates</Tick>
            {preferred.length > 0 && <Tick checked={f.preferred} onChange={tick("preferred")}>Also assess the {preferred.length} preferred {preferred.length === 1 ? "skill" : "skills"}</Tick>}
            <Tick checked={f.release} onChange={tick("release")}>Show each candidate their own percentage once it is marked (never the answers)</Tick>
          </div>
        </>
      ) : step === 1 && people ? (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-2">
            <p className="flex-1 text-sm font-medium text-slate-900">{chosen.length} of {people.eligible.length} eligible {people.eligible.length === 1 ? "candidate" : "candidates"} chosen</p>
            <Button size="sm" variant="ghost" onClick={() => setChosen(people.eligible.map((p) => p.application_id))}>Choose all</Button>
            <Button size="sm" variant="ghost" onClick={() => setChosen([])}>Choose none</Button>
          </div>
          {people.eligible.length > 8 && <Input value={find} onChange={(e) => setFind(e.target.value)} placeholder="Search a name or e-mail" aria-label="Search eligible candidates" />}
          {people.eligible.length ? (
            <ul className="max-h-72 divide-y divide-slate-100 overflow-y-auto rounded-xl border border-slate-200">
              {shown.slice(0, 300).map((p) => (
                <li key={p.application_id}><label className="flex cursor-pointer items-center gap-3 px-3 py-2 hover:bg-slate-50">
                  <input type="checkbox" className="h-4 w-4 accent-[var(--brand)]" checked={chosen.includes(p.application_id)} aria-label={`Invite ${p.candidate}`}
                    onChange={(e) => setChosen((x) => (e.target.checked ? [...x, p.application_id] : x.filter((i) => i !== p.application_id)))} />
                  <span className="min-w-0 flex-1 truncate text-sm text-slate-800">{p.candidate} <span className="text-xs text-slate-500">{p.email}</span></span></label></li>))}
              {shown.length > 300 && <li className="px-3 py-2 text-xs text-slate-500">and {shown.length - 300} more; search to find someone</li>}
            </ul>
          ) : <p className="text-sm text-amber-700">Nobody on this job can be invited now. The reasons are below.</p>}
          {LEFT_OUT.map(([k, label]) => <LeftOut key={k} label={label} people={people[k]} />)}
        </div>
      ) : plan ? <Plan plan={plan} canGenerate={can("questions.manage", "modules.manage")} /> : null}
      {!done && <InlineError error={look.error ?? save.error} />}
    </Dialog>
  );
}

function Tick({ checked, onChange, children }: { checked: boolean; onChange: (e: { target: { checked: boolean } }) => void; children: React.ReactNode }) {
  return <label className="flex cursor-pointer items-center gap-2"><input type="checkbox" className="h-4 w-4 accent-[var(--brand)]" checked={checked} onChange={onChange} /><span>{children}</span></label>;
}

/** The question generator filled in for one skill: at most 50 at a time, spread over the levels. */
const generatorLink = (skill: number, missing: number) => {
  const n = Math.min(50, missing), easy = Math.floor(n * 0.4), hard = Math.floor(n * 0.2);
  return `/admin/bank/generator?skill_id=${skill}&easy=${easy}&medium=${n - easy - hard}&hard=${hard}`;
};

function LeftOut({ label, people }: { label: string; people: PreviewPerson[] }) {
  if (!people.length) return null;
  return (
    <details className="rounded-xl border border-slate-200 px-3 py-2 text-sm">
      <summary className="cursor-pointer font-medium text-slate-700">{label}: {people.length}</summary>
      <ul className="mt-2 max-h-40 space-y-1 overflow-y-auto text-xs text-slate-600">{people.map((p) => <li key={p.application_id}><b className="text-slate-800">{p.candidate}</b> · {p.reason}</li>)}</ul>
    </details>
  );
}

function Plan({ plan, canGenerate }: { plan: AssessmentPreview; canGenerate: boolean }) {
  const mix = (d: Record<string, number>, any: number) => [...["easy", "medium", "hard"].filter((k) => d[k]).map((k) => `${d[k]} ${k}`), ...(any ? [`${any} any level`] : [])].join(", ");
  return (
    <div className="space-y-4 text-sm">
      <div className="flex flex-wrap gap-1.5">
        <span className="meta-chip"><b>{plan.eligible.length}</b> {plan.eligible.length === 1 ? "candidate" : "candidates"}</span>
        <span className="meta-chip"><b>{plan.questions}</b> questions each</span>
        <span className="meta-chip"><b>{plan.duration_minutes}</b> minutes</span>
        <span className="meta-chip">{plan.mode === "proctored" ? "Proctored" : "Normal, no camera"}</span>
        <span className="meta-chip">{plan.unique_papers ? "No shared questions" : "Questions may be shared"}</span>
        <span className="meta-chip">{fmtDateTime(plan.opens_at)} – {fmtDateTime(plan.closes_at)}</span>
      </div>
      {plan.ok ? <p className="flex items-center gap-2 text-emerald-700"><CheckCircle2 className="h-4 w-4" /> There are enough approved questions for everyone.</p> : (
        <div className="rounded-control border border-amber-200 bg-amber-50 px-3 py-2 text-amber-900" role="alert">
          <p className="flex items-center gap-2 font-medium"><AlertTriangle className="h-4 w-4" /> More approved questions are needed</p>
          <ul className="mt-1 space-y-1">{plan.shortage.map((s) => (
            <li key={s.skill_id} className="flex flex-wrap items-center gap-2"><span><b>{s.skill}</b>: {s.missing} more ({s.need} needed, {s.have} approved)</span>
              {canGenerate && <Link className="font-semibold underline" to={generatorLink(s.skill_id, s.missing)}>Generate for approval</Link>}</li>))}</ul>
          {!plan.shortage.length && plan.message && <p className="mt-1">{plan.message}</p>}
          <p className="mt-1 text-xs">Nothing is reused or reduced for you. Add questions, invite fewer people or choose fewer questions.</p>
        </div>
      )}
      <div className="overflow-x-auto rounded-xl border border-slate-200">
        <table className="w-full"><thead><tr className="bg-slate-50 text-left text-xs text-slate-500"><th scope="col" className="px-3 py-2 font-medium">Skill</th><th scope="col" className="px-3 py-2 text-right font-medium">Weight</th>
          <th scope="col" className="px-3 py-2 text-right font-medium">Questions</th><th scope="col" className="px-3 py-2 font-medium">Difficulty</th></tr></thead>
          <tbody className="divide-y divide-slate-100">{plan.skills.map((s) => (
            <tr key={s.skill_id}><td className="px-3 py-1.5 text-slate-800">{s.skill}</td><td className="figure px-3 py-1.5 text-right">{s.weight}</td><td className="figure px-3 py-1.5 text-right">{s.count}</td>
              <td className="px-3 py-1.5 text-xs text-slate-600">{mix(s.difficulty, s.any_difficulty)}</td></tr>))}</tbody></table>
      </div>
      <p className="flex items-center gap-2 text-slate-700">{plan.email_ready ? <><Mail className="h-4 w-4 text-emerald-600" /> Each candidate is e-mailed their own username and password.</>
        : <><MailX className="h-4 w-4 text-amber-600" /> E-mail delivery is not set up: you will get the sign-in details once, to pass on yourself.</>}</p>
      {plan.background && <p className="text-xs text-slate-500">A group this large is prepared in the background; you can follow the progress.</p>}
      {plan.sample.length > 0 && (
        <details className="rounded-xl border border-slate-200 px-3 py-2">
          <summary className="cursor-pointer font-medium text-slate-700">Sample paper ({plan.sample.length} questions)</summary>
          <ol className="mt-2 max-h-72 list-decimal space-y-2 overflow-y-auto pl-5">{plan.sample.map((q, i) => (
            <li key={i}><p className="text-slate-800">{q.scenario ? `${q.scenario} ` : ""}{q.title}</p><p className="text-xs text-slate-500">{q.skill} · {q.difficulty} · {q.marks} {q.marks === 1 ? "mark" : "marks"}</p>
              <ul className="mt-0.5 list-disc pl-4 text-xs text-slate-600">{q.options.map((o, k) => <li key={k}>{o}</li>)}</ul></li>))}</ol>
        </details>
      )}
    </div>
  );
}

function Created({ done }: { done: CreatedAssessment }) {
  if (done.status === "queued") return <CampaignProgress id={done.campaign_id}>{(c) => <CollectCredentials campaign={c} />}</CampaignProgress>;
  return (
    <div className="space-y-3 text-sm">
      <p className="font-medium text-slate-900">{done.candidates} {done.candidates === 1 ? "candidate is" : "candidates are"} invited to one assessment of {done.questions} questions.</p>
      <div className="flex flex-wrap gap-1.5">{done.blueprint.map((b) => <Badge key={b.skill} tone="blue">{b.skill}: {b.count}</Badge>)}</div>
      {done.credentials?.length ? (
        <>
          <p className="rounded-control border border-amber-200 bg-amber-50 px-3 py-2 text-amber-900">E-mail delivery is not set up, so nothing was sent. Pass these sign-in details on yourself now: the passwords cannot be shown again. If one is lost, give that candidate new details from Invitations.</p>
          <CredentialList items={done.credentials} />
        </>
      ) : <p className="text-slate-600">Each candidate is being e-mailed their own username and password. Follow the delivery under Invitations.</p>}
    </div>
  );
}
