/**
 * Drop resumes, see at once how well each fits the job. Every file is read right after its upload; the match, the skills found
 * and the ones missing appear by themselves. A person still says who becomes a candidate, and nobody is contacted.
 */
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Check, ChevronDown, X } from "lucide-react";
import { Badge, Button, Input } from "@/components/ui";
import { useAction } from "@/hooks/useApi";
import { InlineError } from "@/components/shared/organization";
import { ResumeUpload } from "@/features/onboarding/ResumeUpload";
import { get, put } from "@/services/api-client";
import { cn } from "@/utils";
import { MatchDetail } from "./JobResumes";
import { MatchRing } from "./MatchRing";
import { isReading, matchBand, RECRUITMENT_KEYS, resumeStep, type JobResume } from "./model";

type Listing = { resumes: JobResume[] };

/** The resumes added in this dialog, best match first, refreshed quickly while any is still being read. */
export function useDropped(jobId: number | null, ids: number[]) {
  const q = useQuery({
    queryKey: ["recruitment", "resumes", jobId], enabled: !!jobId && ids.length > 0, queryFn: () => get<Listing>(`/recruitment/jobs/${jobId}/resumes`),
    refetchInterval: (s) => { const rows = new Map(s.state.data?.resumes.map((r) => [r.id, r])); return ids.some((id) => !rows.has(id) || isReading(rows.get(id)!)) ? 900 : false; },
  });
  return { rows: (q.data?.resumes ?? []).filter((r) => ids.includes(r.id)), error: q.error };
}

export function ResumeDrop({ jobId, rows, error, skipped, onSkip, onAdded }: {
  jobId: number; rows: JobResume[]; error: unknown; skipped: number[]; onSkip: (id: number) => void; onAdded: (ids: number[]) => void;
}) {
  const refresh = useAction(async () => undefined, { invalidate: [["recruitment", "resumes"]] });
  const reading = rows.filter(isReading).length;
  const strong = rows.filter((r) => matchBand(r.match?.percent ?? null) === "strong").length;
  return (
    <div className="space-y-4">
      <ResumeUpload url={`/recruitment/jobs/${jobId}/resumes`} brief onFile={(r) => { if (r.resume_id) onAdded([r.resume_id]); refresh.mutate(undefined); }} />
      {rows.length > 0 && (
        <section aria-label="Skill match">
          <div className="mb-2 flex flex-wrap items-baseline justify-between gap-2">
            <h3 className="text-sm font-semibold text-slate-900">Skill match</h3>
            <p role="status" className="text-xs text-slate-500">{reading ? `Reading ${reading} of ${rows.length}` : `${rows.length} read${strong ? `, ${strong} strong` : ""}. Best match first.`}</p>
          </div>
          <ul className="space-y-2.5">{rows.map((r) => <Row key={r.id} r={r} picked={!skipped.includes(r.id)} onPick={() => onSkip(r.id)} />)}</ul>
        </section>
      )}
      <InlineError error={error} />
    </div>
  );
}

function Row({ r, picked, onPick }: { r: JobResume; picked: boolean; onPick: () => void }) {
  const [open, setOpen] = useState(false);
  const reading = isReading(r), step = resumeStep(r), m = r.match;
  const wanted = m ? [...m.required, ...m.preferred] : [];
  const have = wanted.filter((s) => s.found), miss = wanted.filter((s) => !s.found);
  return (
    <li className="match-card" data-band={matchBand(m?.percent ?? null) ?? "none"}>
      <div className="flex items-start gap-3.5">
        <MatchRing percent={m?.percent ?? null} reading={reading} />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <span className="min-w-0 truncate text-sm font-semibold text-slate-900">{r.name ?? r.filename}</span>
            {(r.candidate_id || r.status === "failed") && <Badge tone={r.candidate_id ? "green" : "red"}>{r.candidate_id ? "Added" : step.label}</Badge>}
          </div>
          <p className="truncate text-xs text-slate-500">{reading ? "Reading the resume" : [r.email, r.experience_years != null ? `${r.experience_years} years` : null].filter(Boolean).join(" · ") || "No e-mail address in the resume"}</p>
          {reading ? <div className="mt-2 flex gap-1.5" aria-hidden>{[64, 48, 72].map((w) => <span key={w} className="skeleton h-5 rounded-full" style={{ width: w }} />)}</div> : wanted.length > 0 && (
            <ul className="mt-2 flex flex-wrap gap-1.5" aria-label="Skills the job asks for">
              {have.map((s) => <li key={s.skill} className="skill-chip" data-found><Check aria-label="Found" /> {s.skill}</li>)}
              {miss.map((s) => <li key={s.skill} className="skill-chip"><X aria-label="Not found" /> {s.skill}</li>)}
            </ul>)}
          {m && wanted.length > 0 && <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="mt-2 inline-flex items-center gap-1 text-xs font-medium text-accent-700 hover:underline">
            How this was worked out <ChevronDown aria-hidden className={cn("h-3.5 w-3.5 transition-transform", open && "rotate-180")} /></button>}
        </div>
        {step.can === "confirm" && !r.candidate_id && <input type="checkbox" className="mt-1 h-[18px] w-[18px] accent-[var(--brand)]" checked={picked} onChange={onPick} aria-label={`Add ${r.name}`} />}
      </div>
      {open && m && <div className="mt-3 border-t border-slate-100 pt-3"><MatchDetail match={m} /></div>}
      {step.can === "fix" && !r.candidate_id && <Fix r={r} />}
    </li>
  );
}

/** What the resume did not say is typed here; saving adds the person. */
function Fix({ r }: { r: JobResume }) {
  const [name, setName] = useState(r.name ?? "");
  const [email, setEmail] = useState(r.email ?? (r.emails.length > 1 ? r.emails[0] : ""));
  const save = useAction(() => put(`/recruitment/resumes/${r.id}/details`, { full_name: name.trim(), email: email.trim(), phone: r.phone }), { invalidate: RECRUITMENT_KEYS, success: `${name.trim() || "Candidate"} added` });
  return (
    <form className="mt-3 border-t border-slate-100 pt-3" onSubmit={(e) => { e.preventDefault(); save.mutate(undefined); }}>
      <p className="mb-2 text-xs text-slate-600">{r.error ?? (r.email_status === "several" ? "The resume shows several addresses. Choose the candidate's own." : r.email_status === "missing" ? "Type their e-mail address to add them." : "Type their name to add them.")}</p>
      {r.emails.length > 1 && <div role="radiogroup" aria-label="Candidate's e-mail" className="mb-2 flex flex-wrap gap-1.5">{r.emails.map((m) => (
        <button key={m} type="button" role="radio" aria-checked={email === m} onClick={() => setEmail(m)} className={cn("rounded-full border px-2.5 py-1 text-xs", email === m ? "border-accent-600 bg-accent-50 font-medium text-accent-800" : "border-slate-200 text-slate-700")}>{m}</button>))}</div>}
      <div className="flex flex-wrap gap-2">
        <Input className="min-w-[9rem] flex-1" value={name} onChange={(e) => setName(e.target.value)} placeholder="Full name" aria-label={`Full name for ${r.filename}`} />
        <Input className="min-w-[12rem] flex-1" type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="E-mail" aria-label={`E-mail for ${r.filename}`} />
        <Button type="submit" loading={save.isPending} disabled={!name.trim() || !email.includes("@")}>Add</Button>
      </div>
    </form>
  );
}
