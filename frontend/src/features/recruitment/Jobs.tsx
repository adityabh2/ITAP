/**
 * Job openings. A job takes its department, designation and skills from the organisation's own catalogue; required
 * skills are what candidates are assessed on, preferred skills are noted. Candidates are added by dropping their resumes
 * or typing their details; adding the same people again changes nothing.
 */
import { useLayoutEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Briefcase, ClipboardCheck, Plus, UserPlus } from "lucide-react";
import { Link, useSearchParams } from "react-router-dom";
import { Badge, Button, Card, EmptyState, ErrorBox, Input, Loading, PageHeader } from "@/components/ui";
import { get } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { useGlide } from "@/hooks/useGlide";
import { lessMotion } from "@/hooks/useTilt";
import { fmtDate } from "@/utils";
import { AddCandidatesDialog } from "./AddCandidatesDialog";
import { JobDialog } from "./JobDialog";
import { ResultsDialog } from "./ResultsDialog";
import { HiringTrack, Seats } from "./HiringTrack";
import { JobActions } from "./JobActions";
import { JOB_STATUS, takesPeople, type Job } from "./model";

const FILTERS = [["", "In use"], ["open", "Open"], ["draft", "Draft"], ["closed", "Closed"], ["archived", "Archived"]] as const;
const inFilter = (j: Pick<Job, "status">, f: string) => (f ? j.status === f : j.status !== "archived");
/** Long enough for a card to fold away before the list closes the gap. */
const folded = () => new Promise<void>((r) => setTimeout(r, lessMotion() ? 0 : 320));

function StatusFilter({ value, onChange, jobs }: { value: string; onChange: (v: string) => void; jobs: Job[] }) {
  const box = useRef<HTMLDivElement>(null), thumb = useRef<HTMLElement>(null);
  const counts = FILTERS.map(([f]) => jobs.filter((j) => inFilter(j, f)).length);
  useLayoutEffect(() => {
    const place = () => {
      const on = box.current?.querySelector<HTMLElement>('[aria-pressed="true"]');
      if (on && thumb.current) { thumb.current.style.width = `${on.offsetWidth}px`; thumb.current.style.transform = `translateX(${on.offsetLeft}px)`; }
    };
    place();
    window.addEventListener("resize", place);
    return () => window.removeEventListener("resize", place);
  }, [value, counts.join()]);  // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <div ref={box} className="job-tabs" role="group" aria-label="Show jobs">
      <i ref={thumb} aria-hidden />
      {FILTERS.map(([f, l], i) => <button key={f} type="button" aria-pressed={value === f} onClick={() => onChange(f)}>{l}<span>{counts[i]}</span></button>)}
    </div>
  );
}

export default function Jobs() {
  const { can } = useAuth();
  const manage = can("recruitment.manage");
  const [params] = useSearchParams();
  const [status, setStatus] = useState("");
  const [search, setSearch] = useState("");
  const q = useQuery({ queryKey: ["recruitment", "jobs", "all"], queryFn: () => get<Job[]>("/recruitment/jobs?status=all") });
  const [editing, setEditing] = useState<Job | "new" | null>(params.get("new") === "1" && manage ? "new" : null);  // "Create job" on the dashboard
  const [adding, setAdding] = useState<Job | null>(null);
  const [results, setResults] = useState<Job | null>(null);
  const jobs = (q.data ?? []).filter((j) => inFilter(j, status) && (!search.trim() || j.title.toLowerCase().includes(search.trim().toLowerCase())));
  const [leaving, setLeaving] = useState<number | null>(null);
  const grid = useGlide<HTMLDivElement>(jobs.map((j) => j.id).join());
  return (
    <div>
      <PageHeader title="Jobs" description="Create a job, choose the skills it needs and add the people who applied."
        actions={manage && <Button onClick={() => setEditing("new")}><Plus className="h-4 w-4" /> Create job</Button>} />
      <div className="mb-5 flex flex-col gap-3 md:flex-row md:items-center">
        <StatusFilter value={status} onChange={setStatus} jobs={q.data ?? []} />
        <Input className="md:ml-auto md:max-w-xs" value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search job titles" aria-label="Search jobs" />
      </div>
      {q.isLoading ? <Loading /> : q.error ? <ErrorBox error={q.error} onRetry={() => q.refetch()} /> : !jobs.length && (status || search.trim()) ? (
        <Card><EmptyState icon={<Briefcase />} title={status === "archived" && !search.trim() ? "No archived jobs" : "No job matches"} description={status === "archived" && !search.trim() ? "Close a job, then archive it to put it away. Its candidates and results stay." : "Change the search or the status."} /></Card>
      ) : !jobs.length ? (
        <Card><EmptyState icon={<Briefcase />} title="No jobs yet" description="Create a job and pick the skills it needs, then add candidates."
          action={manage ? <Button onClick={() => setEditing("new")}><Plus className="h-4 w-4" /> Create job</Button> : undefined} /></Card>
      ) : (
        <div ref={grid} className="rise-in relative grid grid-cols-1 gap-4 xl:grid-cols-2">
          {jobs.map((j) => (
            <Card key={j.id} className="job-card p-5" data-status={j.status} data-glide={j.id} data-leaving={leaving === j.id || undefined}>
              <div className="flex items-start gap-3">
                <span aria-hidden className="dialog-icon"><Briefcase /></span>
                <div className="min-w-0 flex-1">
                  <h2 className="truncate font-display text-base font-semibold text-slate-900"><Link to={`/admin/recruitment/jobs/${j.id}`} className="hover:text-accent-700">{j.title}</Link></h2>
                  <p className="mt-0.5 text-xs text-slate-500">{[j.department, j.designation, j.location, j.employment_type].filter(Boolean).join(" · ") || "No department set"}</p>
                </div>
                <Badge tone={JOB_STATUS[j.status].tone}>{JOB_STATUS[j.status].label}</Badge>
              </div>
              <div className="mt-3 flex flex-wrap gap-1.5">
                {j.skills.length ? j.skills.map((s) => <Badge key={s.skill_id} tone={s.importance === "required" ? "blue" : "slate"}>{s.skill}{s.importance === "preferred" ? " · preferred" : ""}</Badge>)
                  : <span className="text-xs text-amber-700">No skills chosen yet: an assessment needs required skills.</span>}
              </div>
              <div className="mt-5"><HiringTrack job={j} /></div>
              <div className="mt-4 flex flex-wrap items-center justify-between gap-2">
                <Seats job={j} />
                {j.closes_on && <span className="text-xs text-slate-500">Closes {fmtDate(j.closes_on)}</span>}
              </div>
              <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-slate-100 pt-4">
                {manage && takesPeople(j) && <Button size="sm" onClick={() => setAdding(j)}><UserPlus className="h-3.5 w-3.5" /> Add candidates</Button>}
                <Button size="sm" variant="ghost" asChild><Link to={`/admin/recruitment/candidates?job_id=${j.id}`}>Candidates</Link></Button>
                {j.applications > 0 && <Button size="sm" variant="ghost" onClick={() => setResults(j)}>Results</Button>}
                {manage && takesPeople(j) && j.applications > 0 && <Button size="sm" variant="secondary" asChild><Link to={`/admin/recruitment/create?job=${j.id}`}><ClipboardCheck className="h-3.5 w-3.5" /> Create assessment</Link></Button>}
                {manage && j.status !== "archived" && <Button size="sm" variant="ghost" onClick={() => setEditing(j)}>Edit</Button>}
                {manage && <JobActions job={j} onMove={async (to) => { if (!to || !inFilter({ status: to }, status)) { setLeaving(j.id); await folded(); } }} onSettled={() => setLeaving(null)} />}
              </div>
            </Card>
          ))}
        </div>
      )}
      <JobDialog job={editing} onClose={() => setEditing(null)} />
      <AddCandidatesDialog open={!!adding} jobId={adding?.id} onClose={() => setAdding(null)} />
      <ResultsDialog job={results} onClose={() => setResults(null)} />
    </div>
  );
}
