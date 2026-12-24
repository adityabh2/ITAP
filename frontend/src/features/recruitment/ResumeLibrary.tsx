/** Every candidate's resume in one list: what was read, what still needs a person, and the job it was sent for. */
import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { FileStack, FileUp, SearchX } from "lucide-react";
import { useSearchParams } from "react-router-dom";
import { Badge, Button, Card, DataPagination, Dialog, EmptyState, ErrorBox, Field, Input, Loading, PageHeader, Select, Table, TBody, Td, Th, THead } from "@/components/ui";
import { useAuth } from "@/contexts/AuthContext";
import { useAction } from "@/hooks/useApi";
import { useListParams, useSearchParam } from "@/hooks/useListParams";
import { ResumeUpload } from "@/features/onboarding/ResumeUpload";
import { get, qs } from "@/services/api-client";
import { cn } from "@/utils";
import { ConfirmReady, ResumeDialog } from "./JobResumes";
import { RECRUITMENT_KEYS, resumeStep, STAGE_LABELS, type Job, type JobResume } from "./model";

type State = "reading" | "details" | "confirm" | "review" | "ready";
type Row = JobResume & { job: string | null; skills_to_check: number };
type Listing = { items: Row[]; total: number; counts: Record<State | "all", number> };
const STATES: [State | "", string][] = [["", "All"], ["confirm", "To confirm"], ["details", "Needs details"], ["review", "Skills to check"], ["ready", "Checked"], ["reading", "Being read"]];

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
  const ready = rows.filter((r) => resumeStep(r).can === "confirm");
  const [picked, setPicked] = useState<number[]>([]);
  const page = JSON.stringify(query);
  useEffect(() => setPicked([]), [page]);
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
      {manage && picked.length > 0 && (
        <div role="status" className="mb-3 flex flex-wrap items-center gap-3 rounded-control border border-accent-200 bg-accent-50 px-4 py-2.5 text-sm text-slate-800">
          <span className="flex-1">Checked the names and addresses? Confirmed people become candidates of the job they applied for. Nobody is contacted yet.</span>
          <ConfirmReady ids={picked} onDone={() => setPicked([])} /><Button size="sm" variant="ghost" onClick={() => setPicked([])}>Clear</Button>
        </div>
      )}
      <Card>
        {q.isLoading ? <Loading /> : q.error ? <div className="p-4"><ErrorBox error={q.error} onRetry={() => q.refetch()} /></div> : !rows.length ? (
          c?.all ? <EmptyState icon={<SearchX />} title="No resumes match" description="Try another status, job or name." /> : <EmptyState icon={<FileStack />} title="No resumes yet" description="Upload many at once. TALVO reads the name, e-mail, phone and skills of each one. You check them, then confirm who becomes a candidate." action={upload} />
        ) : (
          <Table>
            <THead>{manage && <Th className="w-10"><input type="checkbox" className="h-4 w-4 accent-[var(--brand)]" aria-label="Choose everybody who can be confirmed" disabled={!ready.length} checked={ready.length > 0 && ready.every((r) => picked.includes(r.id))}
              onChange={(e) => setPicked(e.target.checked ? ready.map((r) => r.id) : [])} /></Th>}<Th>Name</Th><Th>E-mail in the resume</Th><Th>Phone</Th><Th>Skills found</Th><Th>Job</Th><Th>Review</Th><Th /></THead>
            <TBody>{rows.map((r) => {
              const step = resumeStep(r), found = r.match?.required.filter((s) => s.found).map((s) => s.skill) ?? [];
              return (
                <tr key={r.id}>
                  {manage && <Td><input type="checkbox" className="h-4 w-4 accent-[var(--brand)] disabled:opacity-30" aria-label={`Choose ${r.name ?? r.filename}`} disabled={step.can !== "confirm"} checked={picked.includes(r.id)} onChange={(e) => setPicked(e.target.checked ? [...picked, r.id] : picked.filter((x) => x !== r.id))} /></Td>}
                  <Td className="max-w-[14rem]"><span className="block truncate font-medium text-slate-900">{r.name ?? "Not found"}</span><span className="block truncate text-xs text-slate-500">{r.filename}</span></Td>
                  <Td className="max-w-[15rem]">{r.email ? <span className="block truncate">{r.email}</span> : r.email_status === "several" ? <span className="block truncate text-amber-700">{r.emails[0]} and {r.emails.length - 1} more</span> : r.email_status === null ? "—" : <span className="text-red-700">None found</span>}
                    {r.known_candidate && <span className="block truncate text-xs text-slate-500">Already a candidate</span>}</Td>
                  <Td className="whitespace-nowrap tabular-nums">{r.phone ?? "—"}</Td>
                  <Td className="max-w-[14rem]">{r.match?.percent != null ? <><span className="block truncate">{found.slice(0, 3).join(", ") || "None the job asks for"}{found.length > 3 ? ` +${found.length - 3}` : ""}</span><span className="block text-xs tabular-nums text-slate-500">{r.match.percent}% of what the job asks for</span></> : "—"}</Td>
                  <Td className="max-w-[10rem]"><span className="block truncate">{r.job}</span>{r.stage && <span className="block text-xs text-slate-500">{STAGE_LABELS[r.stage] ?? r.stage}</span>}</Td>
                  <Td><Badge tone={step.tone}>{step.label}</Badge></Td>
                  <Td className="text-right"><Button size="sm" variant={step.can === "fix" ? "primary" : "secondary"} aria-label={`Open the resume of ${r.name ?? r.filename}`} onClick={() => setOpen(r.id)}>{step.can === "fix" && manage ? "Fix" : "Open"}</Button></Td>
                </tr>);
            })}</TBody>
          </Table>
        )}
        {!!q.data?.total && <DataPagination {...lp.pager(q.data.total)} noun="resumes" />}
      </Card>
      {uploading && manage && <UploadDialog jobId={Number(lp.get("job_id")) || undefined} onClose={() => setUploading(false)} />}
      {open != null && <ResumeDialog key={open} id={open} manage={manage} onClose={() => setOpen(null)} />}
    </div>
  );
}
