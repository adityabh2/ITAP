/**
 * Recruitment dashboard: job openings, candidates and where applications stand. Figures come from recruitment
 * records only; external candidates are never counted as employees.
 */
import { useQuery } from "@tanstack/react-query";
import { Briefcase, ClipboardCheck, Hourglass, Mail, PlayCircle, UserCheck, UserPlus, Users } from "lucide-react";
import { Link } from "react-router-dom";
import { Badge, Card, CardHeader, EmptyState, ErrorBox, Loading, PageHeader, StatCard, StatGrid } from "@/components/ui";
import { get } from "@/services/api-client";
import { ACCESS_LABELS, STAGE_LABELS, accessTone, type Dashboard, type RecruitmentExam } from "./model";

export default function RecruitmentDashboard() {
  const q = useQuery({ queryKey: ["recruitment", "dashboard"], queryFn: () => get<Dashboard>("/recruitment/dashboard"), refetchInterval: 60_000 });
  const exams = useQuery({ queryKey: ["recruitment", "assessments"], queryFn: () => get<RecruitmentExam[]>("/recruitment/assessments"), refetchInterval: 60_000 });
  const access: Record<string, number> = {};
  for (const x of exams.data ?? []) for (const [k, n] of Object.entries(x.access)) access[k] = (access[k] ?? 0) + n;
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} onRetry={() => q.refetch()} />;
  const d = q.data!;
  const s = d.stages;
  const total = Math.max(1, d.applications);
  return (
    <div className="dash space-y-5">
      <PageHeader title="Recruitment" description="Job openings, external candidates and the hiring pipeline. Candidates are kept apart from employees." />
      <StatGrid className="md:grid-cols-4 xl:grid-cols-8">
        <StatCard icon={<Briefcase />} label="Open positions" value={d.open_jobs} hint={`${d.jobs} job ${d.jobs === 1 ? "opening" : "openings"} in all`} />
        <StatCard icon={<Users />} label="Candidates" value={d.candidates} hint={`${d.applications} ${d.applications === 1 ? "application" : "applications"}`} />
        <StatCard icon={<UserPlus />} label="Not invited yet" value={s.applied} />
        <StatCard icon={<Mail />} label="Invited, not started" value={s.invited + s.assessment_pending} />
        <StatCard icon={<PlayCircle />} label="In progress" value={s.in_progress} />
        <StatCard icon={<Hourglass />} label="Awaiting evaluation" value={s.submitted} tone={s.submitted ? "warn" : "default"} />
        <StatCard icon={<ClipboardCheck />} label="Awaiting your decision" value={s.evaluated} tone={s.evaluated ? "warn" : "default"} />
        <StatCard icon={<UserCheck />} label="Shortlisted" value={s.shortlisted + s.interview} hint={`${s.interview} at interview`} tone="good" />
      </StatGrid>
      <Card>
        <CardHeader title="Sign-in details" description="How candidates' usernames and passwords were delivered. Sent means the mail server accepted the message."
          actions={<Link to="/admin/recruitment/exams" className="text-xs font-semibold text-accent-700 hover:underline">Open exams</Link>} />
        <div className="flex flex-wrap gap-2 p-5">
          {exams.isLoading ? <span className="text-sm text-slate-500">Loading…</span> : exams.error ? <ErrorBox error={exams.error} onRetry={() => exams.refetch()} />
            : !Object.keys(access).length ? <span className="text-sm text-slate-500">None given out yet. They are created with a job's assessment.</span>
            : Object.entries(access).map(([k, n]) => <Badge key={k} tone={accessTone(k)}>{n} {(ACCESS_LABELS[k] ?? k).toLowerCase()}</Badge>)}
        </div>
      </Card>
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
        <Card>
          <CardHeader title="Pipeline" description="Applications at each stage" />
          {!d.applications ? <EmptyState title="No applications yet" description="Add candidates to a job opening to start the pipeline." /> : (
            <ul className="space-y-2.5 p-5">
              {Object.entries(s).filter(([, n]) => n > 0).map(([stage, n]) => (
                <li key={stage}>
                  <div className="mb-1 flex justify-between text-xs"><span className="font-medium text-slate-700">{STAGE_LABELS[stage] ?? stage}</span><span className="figure text-slate-900">{n}</span></div>
                  <div className="bar-track"><span className="bar-fill" style={{ width: `${(n / total) * 100}%` }} /></div>
                </li>
              ))}
            </ul>
          )}
        </Card>
        <Card>
          <CardHeader title="Open positions" description="Applications per job"
            actions={<Link to="/admin/recruitment/jobs" className="text-xs font-semibold text-accent-700 hover:underline">All job openings</Link>} />
          {!d.by_job.length ? <EmptyState icon={<Briefcase />} title="No open positions" description="Create a job opening and choose the skills it needs." /> : (
            <ul className="divide-y divide-slate-100">
              {d.by_job.map((j) => (
                <li key={j.job_id} className="flex items-center gap-3 px-5 py-3">
                  <Link to={`/admin/recruitment/jobs/${j.job_id}`} className="min-w-0 flex-1 truncate text-sm font-medium text-slate-900 hover:text-accent-700">{j.job}</Link>
                  <span className="meta-chip"><b>{j.applications}</b> {j.applications === 1 ? "candidate" : "candidates"}</span>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </div>
  );
}
