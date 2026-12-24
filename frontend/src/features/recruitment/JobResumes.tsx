/**
 * The resumes of one job, compared with what the job asks for. The percentage is arithmetic on the job's own skill list and
 * is always shown with its working. It never moves, rejects or hires anybody.
 */
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Check, Download, FileUp, Minus, RotateCcw, Trash2 } from "lucide-react";
import { Badge, Button, Card, CardHeader, ConfirmButton, Dialog, DialogClose, EmptyState, ErrorBox, Field, Input, KeyValue, Loading, ProgressBar } from "@/components/ui";
import { useAction } from "@/hooks/useApi";
import { del, download, get, post, put } from "@/services/api-client";
import { cn } from "@/utils";
import { ResumeUpload } from "@/features/onboarding/ResumeUpload";
import { SkillReview, type SkillChange } from "@/features/onboarding/SkillReview";
import type { ResumeData } from "@/features/onboarding/model";
import { RECRUITMENT_KEYS, resumeStep, STAGE_LABELS, type JobResume, type Wanted } from "./model";

type Listing = { job: string; job_experience: string | null; resumes: JobResume[]; reading: number };

export function MatchDetail({ match }: { match: NonNullable<JobResume["match"]> }) {
  const list = (title: string, rows: Wanted[]) => rows.length > 0 && (
    <div><h4 className="mb-1 text-xs font-semibold text-slate-500">{title}</h4>
      <ul className="space-y-1.5">{rows.map((s) => (
        <li key={s.skill} className="flex items-start gap-2 text-sm">
          {s.found ? <Check className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" aria-label="Found" /> : <Minus className="mt-0.5 h-4 w-4 shrink-0 text-slate-400" aria-label="Not found" />}
          <span className="min-w-0"><span className={s.found ? "font-medium text-slate-900" : "text-slate-500"}>{s.skill}</span>{s.inferred && <span className="text-xs text-amber-700"> · worked out from the text</span>}
            {s.evidence && <span className="block text-xs text-slate-500">“{s.evidence}”</span>}</span>
        </li>))}</ul></div>
  );
  return <div className="space-y-3">{list("Required", match.required)}{list("Preferred", match.preferred)}{match.experience && <p className="text-sm text-slate-700">Experience: the job asks for “{match.experience.asked}”, the resume {match.experience.years == null ? "does not say" : `shows ${match.experience.years} years`}{match.experience.met == null ? "" : match.experience.met ? " (enough)" : " (less)"}. This is not part of the percentage.</p>}<p className="text-xs text-slate-500">{match.calculation}</p></div>;
}

export function ResumeDialog({ id, manage, onClose }: { id: number; manage: boolean; onClose: () => void }) {
  const q = useQuery({ queryKey: ["recruitment", "resume", id], queryFn: () => get<JobResume & { data: ResumeData | null }>(`/recruitment/resumes/${id}`),
    refetchInterval: (s) => (["queued", "processing"].includes(s.state.data?.status ?? "") ? 3000 : false) });
  const r = q.data;
  const [d, setD] = useState<{ full_name: string; email: string; phone: string } | null>(null);
  const v = d ?? { full_name: r?.name ?? "", email: r?.email ?? (r?.email_status === "several" ? r.emails[0] : "") ?? "", phone: r?.phone ?? "" };
  const act = useAction(({ run }: { run: () => Promise<unknown> }) => run(), { invalidate: RECRUITMENT_KEYS });
  const base = `/recruitment/resumes/${id}`;
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} wide title={r?.name ?? r?.filename ?? "Resume"} description={r?.email ?? undefined}
      footer={r && <>
        {manage && <ConfirmButton size="md" variant="ghost" title="Delete this resume?" confirmLabel="Delete" message="The file and what was read from it are deleted for good. The candidate and their application stay." onConfirm={() => act.mutateAsync({ run: () => del(base) }).then(onClose)}><Trash2 className="h-4 w-4" /> Delete</ConfirmButton>}
        {manage && !["queued", "processing"].includes(r.status) && <Button variant="secondary" disabled={act.isPending} onClick={() => act.mutate({ run: () => post(`${base}/read-again`) })}><RotateCcw className="h-4 w-4" /> Read again</Button>}
        <Button variant="secondary" onClick={() => download(`${base}/file`, r.filename)}><Download className="h-4 w-4" /> Download</Button><Button onClick={onClose}>Close</Button></>}>
      {q.isLoading ? <Loading /> : q.error || !r ? <ErrorBox error={q.error} onRetry={() => q.refetch()} /> : (
        <div className="space-y-5">
          {r.error && <p role="alert" className="rounded-control border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-sm text-amber-800">{r.error}</p>}
          {manage && r.editable && !["queued", "processing"].includes(r.status) && (
            <div className="rounded-control border border-slate-200 p-4">
              <p className="mb-3 text-sm text-slate-700">{r.candidate_id ? "You can correct these until the candidate is invited." : r.email_status === "several" ? "The resume shows several e-mail addresses. Choose the candidate's own." : r.email_status === "missing" ? "No e-mail address was found. Ask the candidate for it; nobody can be invited without one." : r.known_candidate ? `${r.known_candidate} is already a candidate with this address. Confirming adds this job to the same person.` : "Check what was read, then confirm. That adds them as a candidate."}</p>
              {r.emails.length > 1 && <div role="radiogroup" aria-label="Candidate's e-mail" className="mb-3 flex flex-wrap gap-2">{r.emails.map((m, i) => (
                <button key={m} type="button" role="radio" aria-checked={v.email === m} onClick={() => setD({ ...v, email: m })} className={cn("rounded-full border px-3 py-1.5 text-sm transition-colors", v.email === m ? "border-accent-600 bg-accent-50 font-medium text-accent-800" : "border-slate-200 text-slate-700 hover:border-slate-300")}>{m}{i === 0 && <span className="font-normal text-slate-500"> · likely</span>}</button>))}</div>}
              <div className="grid gap-3 sm:grid-cols-3">
                <Field label="Full name"><Input value={v.full_name} onChange={(e) => setD({ ...v, full_name: e.target.value })} /></Field>
                <Field label="E-mail"><Input type="email" value={v.email} onChange={(e) => setD({ ...v, email: e.target.value })} /></Field>
                <Field label="Phone"><Input value={v.phone} onChange={(e) => setD({ ...v, phone: e.target.value })} /></Field>
              </div>
              <div className="mt-3 flex justify-end"><Button size="sm" loading={act.isPending} disabled={!v.full_name.trim() || !v.email.includes("@") || (!!r.candidate_id && !d)} onClick={() => act.mutate({ run: () => put(`${base}/details`, { full_name: v.full_name.trim(), email: v.email.trim(), phone: v.phone.trim() || null }) })}>{r.candidate_id ? "Save corrections" : "Confirm candidate"}</Button></div>
            </div>
          )}
          <KeyValue items={[["Experience", r.experience_years != null ? `${r.experience_years} years` : "Not stated"], ["Phone", r.phone]]} />
          {r.match && <div><h3 className="mb-2 text-sm font-semibold text-slate-900">Match with this job{r.match.percent != null ? `: ${r.match.percent}%` : ""}</h3><MatchDetail match={r.match} /></div>}
          {r.skills && <div className="-mx-1 rounded-control border border-slate-200"><SkillReview skills={r.skills} editable={manage} busy={act.isPending} onChange={(sid, c: SkillChange) => act.mutate({ run: () => put(`${base}/skills/${sid}`, c) })} /></div>}
        </div>
      )}
    </Dialog>
  );
}

type Confirmed = { added: number; results: { id: number; filename: string; result: string; message: string | null }[] };
/** Adds the people behind these resumes in one go. Only those with a name and exactly one address are ever offered. */
export function ConfirmReady({ ids, onDone }: { ids: number[]; onDone?: () => void }) {
  const go = useAction(() => post<Confirmed>("/recruitment/resumes/confirm", { ids }), { invalidate: RECRUITMENT_KEYS, onSuccess: onDone,
    success: (r: Confirmed) => { const left = r.results.filter((x) => !["added", "already"].includes(x.result)); return `${r.added} ${r.added === 1 ? "candidate" : "candidates"} added${left.length ? `. ${left.length} not added: ${left[0].message}` : ""}`; } });
  if (!ids.length) return null;
  return <Button size="sm" loading={go.isPending} onClick={() => go.mutate(undefined)}><Check className="h-3.5 w-3.5" /> Confirm {ids.length} {ids.length === 1 ? "candidate" : "candidates"}</Button>;
}

export function JobResumes({ jobId, manage, active }: { jobId: number; manage: boolean; active: boolean }) {
  const q = useQuery({ queryKey: ["recruitment", "resumes", jobId], queryFn: () => get<Listing>(`/recruitment/jobs/${jobId}/resumes`), refetchInterval: (s) => (s.state.data?.reading ? 3000 : false) });
  const [upload, setUpload] = useState(false);
  const [open, setOpen] = useState<number | null>(null);
  const [all, setAll] = useState(false);
  const refresh = useAction(async () => undefined, { invalidate: RECRUITMENT_KEYS });
  const rows = q.data?.resumes ?? [];
  const add = manage && active && <Button size="sm" variant="secondary" onClick={() => setUpload(true)}><FileUp className="h-3.5 w-3.5" /> Upload resumes</Button>;
  return (
    <Card className="mb-4">
      <CardHeader title="Resumes" description="Best match with this job's skills first. A match helps you read in order; it decides nothing." actions={rows.length > 0 && <span className="flex flex-wrap gap-2">{manage && active && <ConfirmReady ids={rows.filter((r) => resumeStep(r).can === "confirm").map((r) => r.id)} />}{add}</span>} />
      {q.isLoading ? <Loading /> : q.error ? <div className="p-4"><ErrorBox error={q.error} onRetry={() => q.refetch()} /></div> : !rows.length ? (
        <EmptyState title="No resumes yet" description="Upload many at once. TALVO reads the name, e-mail and skills of each; you confirm who becomes a candidate." action={add} />
      ) : (
        <>
          {!!q.data?.reading && <p role="status" className="animate-pulse border-b border-slate-100 px-5 py-2 text-xs text-slate-600">Reading {q.data.reading} {q.data.reading === 1 ? "resume" : "resumes"}</p>}
          <ul className="divide-y divide-slate-100">
            {(all ? rows : rows.slice(0, 8)).map((r) => (
              <li key={r.id}><button type="button" onClick={() => setOpen(r.id)} className="flex w-full flex-wrap items-center gap-x-5 gap-y-2 px-5 py-3 text-left transition-colors hover:bg-slate-50">
                <span className="min-w-[12rem] flex-1"><span className="block truncate text-sm font-medium text-slate-900">{r.name ?? r.filename}</span>
                  <span className="block truncate text-xs text-slate-500">{[r.email, r.experience_years != null ? `${r.experience_years} years` : null].filter(Boolean).join(" · ") || "No e-mail found"}</span></span>
                <span className="w-44">{r.match?.percent != null ? <><span className="mb-1 flex justify-between text-xs"><span className="text-slate-500">{r.match.required.filter((s) => s.found).length} of {r.match.required.length} required</span><b className="tabular-nums text-slate-900">{r.match.percent}%</b></span><ProgressBar value={r.match.percent} /></>
                  : <span className="text-xs text-slate-500">{["queued", "processing"].includes(r.status) ? "Reading" : "No match worked out"}</span>}</span>
                <span className="w-36 text-right">{r.stage ? <Badge tone="slate">{STAGE_LABELS[r.stage] ?? r.stage}</Badge> : <Badge tone={resumeStep(r).tone}>{resumeStep(r).label}</Badge>}</span>
              </button></li>
            ))}
          </ul>
          {rows.length > 8 && <div className={cn("border-t border-slate-100 px-5 py-2 text-center")}><Button size="sm" variant="ghost" onClick={() => setAll(!all)}>{all ? "Show fewer" : `Show all ${rows.length}`}</Button></div>}
        </>
      )}
      <Dialog open={upload} onOpenChange={setUpload} title="Upload candidates' resumes" description="Each resume is read and compared with this job. Nobody is contacted." footer={<DialogClose asChild><Button>Done</Button></DialogClose>}>
        <ResumeUpload url={`/recruitment/jobs/${jobId}/resumes`} onDone={() => refresh.mutate(undefined)} />
      </Dialog>
      {open != null && <ResumeDialog key={open} id={open} manage={manage} onClose={() => setOpen(null)} />}
    </Card>
  );
}
