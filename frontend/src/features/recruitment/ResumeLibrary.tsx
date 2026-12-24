/** Every candidate's resume in one list: what was read, what still needs a person, and the job it was sent for. */
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { FileStack, FileUp, SearchX } from "lucide-react";
import { useSearchParams } from "react-router-dom";
import { Badge, Button, Card, DataPagination, Dialog, EmptyState, ErrorBox, Field, Input, Loading, PageHeader, ProgressBar, Select } from "@/components/ui";
import { useAuth } from "@/contexts/AuthContext";
import { useAction } from "@/hooks/useApi";
import { useListParams, useSearchParam } from "@/hooks/useListParams";
import { ResumeUpload } from "@/features/onboarding/ResumeUpload";
import { get, qs } from "@/services/api-client";
import { cn, fmtDateTime } from "@/utils";
import { ResumeDialog } from "./JobResumes";
import { RECRUITMENT_KEYS, STAGE_LABELS, stageTone, type Job, type JobResume } from "./model";

type State = "reading" | "details" | "review" | "ready";
type Row = JobResume & { job: string | null; skills_to_check: number };
type Listing = { items: Row[]; total: number; counts: Record<State | "all", number> };
const STATES: [State | "", string][] = [["", "All"], ["details", "Needs details"], ["review", "Skills to check"], ["ready", "Checked"], ["reading", "Being read"]];

export function UploadDialog({ jobId, onClose }: { jobId?: number; onClose: () => void }) {
  const jobs = useQuery({ queryKey: ["recruitment", "jobs", ""], queryFn: () => get<Job[]>("/recruitment/jobs") });
  const open = (jobs.data ?? []).filter((j) => j.status !== "closed");
  const [picked, setPicked] = useState<number | null>(null);
  const job = picked ?? jobId ?? (open.length === 1 ? open[0].id : null);
  const refresh = useAction(async () => undefined, { invalidate: RECRUITMENT_KEYS });
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title="Upload candidates' resumes" description="Each resume is read and compared with the job. Nobody is contacted." footer={<Button onClick={onClose}>Done</Button>}>
      <Field label="Job" className="mb-4"><Select value={job ?? ""} onChange={(e) => setPicked(Number(e.target.value) || null)}><option value="">Choose the job these people applied for</option>{open.map((j) => <option key={j.id} value={j.id}>{j.title}</option>)}</Select></Field>
      {job ? <ResumeUpload key={job} url={`/recruitment/jobs/${job}/resumes`} onDone={() => refresh.mutate(undefined)} />
        : <p className="text-sm text-slate-500">{jobs.isLoading ? "Loading jobs" : open.length ? "Choose a job first, then add the files." : "There is no open job yet. Create one under Jobs."}</p>}
    </Dialog>
  );
}

export default function ResumeLibrary() {
  const { can } = useAuth();
  const manage = can("recruitment.manage");
  const lp = useListParams();
  const [term, setTerm] = useSearchParam(lp);
  const [params, setParams] = useSearchParams();
  const [open, setOpen] = useState<number | null>(null);
  const uploading = params.get("upload") === "1";
  const setUploading = (on: boolean) => setParams((p) => { const n = new URLSearchParams(p); if (on) n.set("upload", "1"); else n.delete("upload"); return n; }, { replace: true });
  const { upload: _hidden, ...query } = lp.query as Record<string, unknown>;
  const jobs = useQuery({ queryKey: ["recruitment", "jobs", ""], queryFn: () => get<Job[]>("/recruitment/jobs") });
  const q = useQuery({ queryKey: ["recruitment", "resumes", "all", query], queryFn: () => get<Listing>(`/recruitment/resumes${qs(query)}`), placeholderData: (old) => old,
    refetchInterval: (s) => (s.state.data?.counts.reading ? 3000 : false) });
  const state = lp.get("state"), c = q.data?.counts, rows = q.data?.items ?? [];
  const upload = manage && <Button onClick={() => setUploading(true)}><FileUp className="h-4 w-4" /> Upload resumes</Button>;
  return (
    <div>
      <PageHeader title="Resume Management" actions={upload} />
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <div role="group" aria-label="Status" className="seg">
          {STATES.map(([k, label]) => <button key={k} type="button" aria-pressed={state === k} onClick={() => lp.set({ state: k })} className={cn("seg-btn", state === k && "seg-on")}>{label}{c && <span className="ml-1.5 tabular-nums opacity-70">{c[k || "all"]}</span>}</button>)}
        </div>
        <Select className="w-full sm:w-56" aria-label="Job" value={lp.get("job_id")} onChange={(e) => lp.set({ job_id: e.target.value })}><option value="">Every job</option>{(jobs.data ?? []).map((j) => <option key={j.id} value={j.id}>{j.title}</option>)}</Select>
        <Input className="w-full sm:w-64" value={term} placeholder="Name, e-mail or file" aria-label="Search resumes" onChange={(e) => setTerm(e.target.value)} />
      </div>
      <Card>
        {q.isLoading ? <Loading /> : q.error ? <div className="p-4"><ErrorBox error={q.error} onRetry={() => q.refetch()} /></div> : !rows.length ? (
          c?.all ? <EmptyState icon={<SearchX />} title="No resumes match" description="Try another status, job or name." /> : <EmptyState icon={<FileStack />} title="No resumes yet" description="Upload many at once. TALVO reads each one, adds the candidate and shows how it fits the job." action={upload} />
        ) : (
          <ul className="divide-y divide-slate-100">{rows.map((r) => (
            <li key={r.id}><button type="button" onClick={() => setOpen(r.id)} className="flex w-full flex-wrap items-center gap-x-6 gap-y-2 px-5 py-3.5 text-left transition-colors hover:bg-slate-50">
              <span className="min-w-[13rem] flex-1"><span className="block truncate text-sm font-medium text-slate-900">{r.name ?? r.filename}</span><span className="block truncate text-xs text-slate-500">{r.email ?? "No e-mail found"} · added {fmtDateTime(r.uploaded_at)}</span></span>
              <span className="w-44 min-w-0 truncate text-sm text-slate-700">{r.job}</span>
              <span className="w-40">{r.match?.percent != null ? <><span className="mb-1 flex justify-between text-xs"><span className="text-slate-500">Match</span><b className="tabular-nums text-slate-900">{r.match.percent}%</b></span><ProgressBar value={r.match.percent} /></> : <span className="text-xs text-slate-500">{["queued", "processing"].includes(r.status) ? "Being read" : "No match worked out"}</span>}</span>
              <span className="flex w-40 flex-wrap lg:justify-end gap-1.5">{r.needs_details ? <Badge tone="amber">{r.status === "failed" ? "Not readable" : "Needs details"}</Badge> : r.skills_to_check ? <Badge tone="blue">{r.skills_to_check} to check</Badge> : r.status === "ready" ? <Badge tone="green">Checked</Badge> : null}
                {r.stage && <Badge tone={stageTone(r.stage)}>{STAGE_LABELS[r.stage] ?? r.stage}</Badge>}</span>
            </button></li>))}</ul>
        )}
        {!!q.data?.total && <DataPagination {...lp.pager(q.data.total)} noun="resumes" />}
      </Card>
      {uploading && manage && <UploadDialog jobId={Number(lp.get("job_id")) || undefined} onClose={() => setUploading(false)} />}
      {open != null && <ResumeDialog key={open} id={open} manage={manage} onClose={() => setOpen(null)} />}
    </div>
  );
}
