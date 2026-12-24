/** The pieces of the recruitment assessment flow: who is left out and why, what will be created, and what was created. */
import type { ReactNode } from "react";
import { AlertTriangle, CheckCircle2, Mail, MailX } from "lucide-react";
import { Link } from "react-router-dom";
import { Badge } from "@/components/ui";
import { CampaignProgress } from "@/components/shared/CampaignProgress";
import { fmtDateTime } from "@/utils";
import { CollectCredentials, CredentialList } from "./Credentials";
import type { AssessmentPreview, CreatedAssessment, PreviewPerson } from "./model";

export function Tick({ checked, onChange, children }: { checked: boolean; onChange: (e: { target: { checked: boolean } }) => void; children: ReactNode }) {
  return <label className="flex cursor-pointer items-center gap-2"><input type="checkbox" className="h-4 w-4 accent-[var(--brand)]" checked={checked} onChange={onChange} /><span>{children}</span></label>;
}

/** The question generator filled in for one skill: at most 50 at a time, spread over the levels. */
const generatorLink = (skill: number, missing: number) => {
  const n = Math.min(50, missing), easy = Math.floor(n * 0.4), hard = Math.floor(n * 0.2);
  return `/admin/bank/generator?skill_id=${skill}&easy=${easy}&medium=${n - easy - hard}&hard=${hard}`;
};

export function LeftOut({ label, people }: { label: string; people: PreviewPerson[] }) {
  if (!people.length) return null;
  return (
    <details className="rounded-xl border border-slate-200 px-3 py-2 text-sm">
      <summary className="cursor-pointer font-medium text-slate-700">{label}: {people.length}</summary>
      <ul className="mt-2 max-h-40 space-y-1 overflow-y-auto text-xs text-slate-600">{people.map((p) => <li key={p.application_id}><b className="text-slate-800">{p.candidate}</b> · {p.reason}</li>)}</ul>
    </details>
  );
}

export function Plan({ plan, canGenerate }: { plan: AssessmentPreview; canGenerate: boolean }) {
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

export function Created({ done }: { done: CreatedAssessment }) {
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
