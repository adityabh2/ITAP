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
import type { ResumeData, ResumeFile } from "@/features/onboarding/model";
import { RECRUITMENT_KEYS, STAGE_LABELS } from "./model";

type Wanted = { skill: string; found: boolean; inferred: boolean; evidence: string | null; context: string | null };
export type JobResume = ResumeFile & {
  job_id: number; candidate_id: number | null; name: string | null; email: string | null; phone: string | null; experience_years: number | null; application_id: number | null;
  stage: string | null; needs_details: boolean; match: { percent: number | null; calculation: string; required: Wanted[]; preferred: Wanted[] } | null;
};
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
  return <div className="space-y-3">{list("Required", match.required)}{list("Preferred", match.preferred)}<p className="text-xs text-slate-500">{match.calculation}</p></div>;
}

function ResumeDialog({ id, manage, onClose }: { id: number; manage: boolean; onClose: () => void }) {
  const q = useQuery({ queryKey: ["recruitment", "resume", id], queryFn: () => get<JobResume & { data: ResumeData | null }>(`/recruitment/resumes/${id}`),
    refetchInterval: (s) => (["queued", "processing"].includes(s.state.data?.status ?? "") ? 3000 : false) });
  const r = q.data;
  const [d, setD] = useState<{ full_name: string; email: string; phone: string } | null>(null);
  const v = d ?? { full_name: r?.name ?? "", email: r?.email ?? "", phone: r?.phone ?? "" };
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
          {r.needs_details && manage && (
            <div className="rounded-control border border-slate-200 p-4">
              <p className="mb-3 text-sm text-slate-700">Fill in the name and e-mail to add this person to the job.</p>
              <div className="grid gap-3 sm:grid-cols-3">
                <Field label="Full name"><Input value={v.full_name} onChange={(e) => setD({ ...v, full_name: e.target.value })} /></Field>
                <Field label="E-mail"><Input type="email" value={v.email} onChange={(e) => setD({ ...v, email: e.target.value })} /></Field>
                <Field label="Phone"><Input value={v.phone} onChange={(e) => setD({ ...v, phone: e.target.value })} /></Field>
              </div>
              <div className="mt-3 flex justify-end"><Button size="sm" loading={act.isPending} disabled={!v.full_name.trim() || !v.email.includes("@")} onClick={() => act.mutate({ run: () => put(`${base}/details`, { full_name: v.full_name.trim(), email: v.email.trim(), phone: v.phone.trim() || null }) })}>Add candidate</Button></div>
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
      <CardHeader title="Resumes" description="Best match with this job's skills first. A match helps you read in order; it decides nothing." actions={rows.length > 0 && add} />
      {q.isLoading ? <Loading /> : q.error ? <div className="p-4"><ErrorBox error={q.error} onRetry={() => q.refetch()} /></div> : !rows.length ? (
        <EmptyState title="No resumes yet" description="Upload many at once. Each becomes a candidate of this job, compared with the skills it asks for." action={add} />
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
                <span className="w-36 text-right">{r.needs_details ? <Badge tone="amber">{r.status === "failed" ? "Not readable" : "Needs details"}</Badge> : r.stage ? <Badge tone="slate">{STAGE_LABELS[r.stage] ?? r.stage}</Badge> : null}</span>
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
