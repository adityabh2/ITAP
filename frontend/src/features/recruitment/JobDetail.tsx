/** One job opening: its skills, where its candidates are, its exams, and everyone's results side by side. */
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, ClipboardCheck, UserPlus } from "lucide-react";
import { Link, useParams } from "react-router-dom";
import { Badge, Button, Card, CardHeader, EmptyState, ErrorBox, Loading, PageHeader } from "@/components/ui";
import { get } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { fmtDateTime } from "@/utils";
import { AddCandidatesDialog } from "./AddCandidatesDialog";
import { AssessmentDialog } from "./AssessmentDialog";
import { JobDialog } from "./JobDialog";
import { JobResumes } from "./JobResumes";
import { ResultsTable } from "./ResultsDialog";
import { PIPELINE, PROGRESS_LABELS, pipelineCounts, type Job, type RecruitmentExam } from "./model";

export default function JobDetail() {
  const { id } = useParams();
  const { can } = useAuth();
  const manage = can("recruitment.manage");
  const job = useQuery({ queryKey: ["recruitment", "job", id], queryFn: () => get<Job>(`/recruitment/jobs/${id}`) });
  const exams = useQuery({ queryKey: ["recruitment", "assessments"], queryFn: () => get<RecruitmentExam[]>("/recruitment/assessments") });
  const [open, setOpen] = useState<"edit" | "add" | "assess" | null>(null);
  if (job.isLoading) return <Loading />;
  if (job.error || !job.data) return <ErrorBox error={job.error} onRetry={() => job.refetch()} />;
  const j = job.data;
  const counts = pipelineCounts([j]);
  const mine = (exams.data ?? []).filter((x) => x.job_id === j.id);
  const active = manage && j.status !== "closed";
  const close = () => setOpen(null);
  return (
    <div>
      <Link to="/admin/recruitment/jobs" className="mb-3 inline-flex items-center gap-1 text-xs text-slate-500 hover:text-slate-800"><ArrowLeft className="h-3.5 w-3.5" /> Jobs</Link>
      <PageHeader title={j.title}
        description={<span className="flex flex-wrap items-center gap-2"><Badge tone={j.status === "open" ? "green" : j.status === "draft" ? "amber" : "slate"}>{j.status === "open" ? "Open" : j.status === "draft" ? "Draft" : "Closed"}</Badge>
          <span>{[j.department, j.designation, j.location, j.experience, j.employment_type].filter(Boolean).join(" · ")}</span></span>}
        actions={<>
          {manage && <Button variant="secondary" onClick={() => setOpen("edit")}>Edit</Button>}
          {active && <Button variant="secondary" onClick={() => setOpen("add")}><UserPlus className="h-4 w-4" /> Add candidates</Button>}
          {active && j.applications > 0 && <Button onClick={() => setOpen("assess")}><ClipboardCheck className="h-4 w-4" /> Create Assessment</Button>}
        </>} />
      {/* One strip instead of nine cards: the job's candidates, stage by stage. */}
      <Card className="mb-4 overflow-x-auto">
        <dl className="flex min-w-[640px] divide-x divide-slate-100">
          {PIPELINE.map((c) => (
            <div key={c.label} className="flex-1 px-4 py-3">
              <dt className="text-xs text-slate-500">{c.label}</dt>
              <dd className={`text-lg font-semibold tabular-nums ${counts[c.label] ? "text-slate-900" : "text-slate-400"}`}>{counts[c.label]}</dd>
            </div>
          ))}
        </dl>
      </Card>
      <div className="mb-4 grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader title="Skills" description="Candidates are assessed on the required ones" />
          <div className="space-y-3 p-5">
            <div className="flex flex-wrap gap-1.5">
              {j.skills.length ? j.skills.map((s) => <Badge key={s.skill_id} tone={s.importance === "required" ? "blue" : "slate"}>{s.skill}{s.weight !== 1 ? ` ×${s.weight}` : ""}{s.importance === "preferred" ? " · preferred" : ""}</Badge>)
                : <span className="text-sm text-amber-700">No skills chosen. Edit the job and pick the skills it requires.</span>}
            </div>
            {j.hiring_manager && <p className="text-sm text-slate-600">Hiring manager: {j.hiring_manager}</p>}
            {j.description && <p className="whitespace-pre-line text-sm text-slate-600">{j.description}</p>}
          </div>
        </Card>
        <Card>
          <CardHeader title="Assessments" description="Created for this job" />
          {exams.isLoading ? <Loading /> : exams.error ? <div className="p-4"><ErrorBox error={exams.error} onRetry={() => exams.refetch()} /></div> : !mine.length ? (
            <EmptyState title="No assessment yet" description={j.applications ? "Create an assessment to invite everyone who applied." : "Add candidates first, then create the assessment."} />
          ) : (
            <ul className="divide-y divide-slate-100">
              {mine.map((x) => (
                <li key={x.instance_id} className="px-5 py-3">
                  <div className="flex items-center justify-between gap-2"><span className="truncate text-sm font-medium text-slate-900">{x.name}</span>
                    <Badge tone={x.state === "open" ? "green" : x.state === "upcoming" ? "blue" : "slate"}>{x.state === "open" ? "Open" : x.state === "upcoming" ? "Upcoming" : "Closed"}</Badge></div>
                  <p className="mt-0.5 text-xs text-slate-500">Until {fmtDateTime(x.closes_at)} · {Object.entries(x.progress).map(([k, n]) => `${n} ${(PROGRESS_LABELS[k] ?? k).toLowerCase()}`).join(" · ")}</p>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
      <JobResumes jobId={j.id} manage={manage} active={j.status !== "closed"} />
      <Card>
        <CardHeader title="Compare candidates" description="Best result first. Scores inform a decision; they do not make it."
          actions={<Link to={`/admin/recruitment/candidates?job_id=${j.id}`} className="text-xs font-semibold text-accent-700 hover:underline">Open in Candidates</Link>} />
        <div className="p-4"><ResultsTable jobId={j.id} jobTitle={j.title} /></div>
      </Card>
      <JobDialog job={open === "edit" ? j : null} onClose={close} />
      <AddCandidatesDialog job={open === "add" ? j : null} onClose={close} />
      <AssessmentDialog job={open === "assess" ? j : null} onClose={close} />
    </div>
  );
}
