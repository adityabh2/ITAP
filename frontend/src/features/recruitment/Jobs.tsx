/**
 * Job openings. A job takes its department, designation and skills from the organisation's own catalogue; required
 * skills are what candidates are assessed on, preferred skills are noted. Candidates are added by dropping their resumes
 * or typing their details; adding the same people again changes nothing.
 */
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Briefcase, ClipboardCheck, Plus, UserPlus } from "lucide-react";
import { Link, useSearchParams } from "react-router-dom";
import { Badge, Button, Card, EmptyState, ErrorBox, Input, Loading, PageHeader, Select } from "@/components/ui";
import { get } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { AddCandidatesDialog } from "./AddCandidatesDialog";
import { JobDialog } from "./JobDialog";
import { ResultsDialog } from "./ResultsDialog";
import { type Job } from "./model";

export default function Jobs() {
  const { can } = useAuth();
  const manage = can("recruitment.manage");
  const [params] = useSearchParams();
  const [status, setStatus] = useState("");
  const [search, setSearch] = useState("");
  const q = useQuery({ queryKey: ["recruitment", "jobs", status], queryFn: () => get<Job[]>(`/recruitment/jobs${status ? `?status=${status}` : ""}`) });
  const [editing, setEditing] = useState<Job | "new" | null>(params.get("new") === "1" && manage ? "new" : null);  // "Create job" on the dashboard
  const [adding, setAdding] = useState<Job | null>(null);
  const [results, setResults] = useState<Job | null>(null);
  const jobs = (q.data ?? []).filter((j) => !search.trim() || j.title.toLowerCase().includes(search.trim().toLowerCase()));
  return (
    <div>
      <PageHeader title="Jobs" description="Create a job, choose the skills it needs and add the people who applied."
        actions={manage && <Button onClick={() => setEditing("new")}><Plus className="h-4 w-4" /> Create job</Button>} />
      <div className="mb-4 grid grid-cols-1 gap-2 sm:grid-cols-4">
        <Input className="sm:col-span-3" value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search job titles" aria-label="Search jobs" />
        <Select value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Status">
          <option value="">Any status</option><option value="open">Open</option><option value="draft">Draft</option><option value="closed">Closed</option>
        </Select>
      </div>
      {q.isLoading ? <Loading /> : q.error ? <ErrorBox error={q.error} onRetry={() => q.refetch()} /> : !jobs.length ? (
        <Card><EmptyState icon={<Briefcase />} title="No jobs yet" description="Create a job and pick the skills it needs, then add candidates."
          action={manage ? <Button onClick={() => setEditing("new")}><Plus className="h-4 w-4" /> Create job</Button> : undefined} /></Card>
      ) : (
        <div className="rise-in grid grid-cols-1 gap-4 lg:grid-cols-2">
          {jobs.map((j) => (
            <Card key={j.id} className="job-card p-5" data-status={j.status}>
              <div className="flex items-start gap-3">
                <span aria-hidden className="dialog-icon"><Briefcase /></span>
                <div className="min-w-0 flex-1">
                  <h2 className="truncate font-display text-base font-semibold text-slate-900"><Link to={`/admin/recruitment/jobs/${j.id}`} className="hover:text-accent-700">{j.title}</Link></h2>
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
              </div>
              <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-slate-100 pt-4">
                {manage && j.status !== "closed" && <Button size="sm" onClick={() => setAdding(j)}><UserPlus className="h-3.5 w-3.5" /> Add candidates</Button>}
                <Button size="sm" variant="ghost" asChild><Link to={`/admin/recruitment/candidates?job_id=${j.id}`}>Candidates</Link></Button>
                {j.applications > 0 && <Button size="sm" variant="ghost" onClick={() => setResults(j)}>Results</Button>}
                {manage && j.status !== "closed" && j.applications > 0 && <Button size="sm" variant="secondary" asChild><Link to={`/admin/recruitment/create?job=${j.id}`}><ClipboardCheck className="h-3.5 w-3.5" /> Create assessment</Link></Button>}
                {manage && <Button size="sm" variant="ghost" onClick={() => setEditing(j)}>Edit</Button>}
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
