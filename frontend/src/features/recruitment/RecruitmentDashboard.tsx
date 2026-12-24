/**
 * Recruitment dashboard: job openings, candidates and where applications stand. Figures come from recruitment
 * records only; external candidates are never counted as employees.
 */
import { useQuery } from "@tanstack/react-query";
import { Briefcase, CheckCircle2, ChevronRight, Hourglass, UserCheck, Users } from "lucide-react";
import { Link } from "react-router-dom";
import { Card, CardHeader, EmptyState, ErrorBox, Loading, PageHeader, StatCard, StatGrid } from "@/components/ui";
import { get } from "@/services/api-client";
import { PIPELINE, pipelineCounts, type Dashboard } from "./model";

export default function RecruitmentDashboard() {
  const q = useQuery({ queryKey: ["recruitment", "dashboard"], queryFn: () => get<Dashboard>("/recruitment/dashboard"), refetchInterval: 60_000 });
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} onRetry={() => q.refetch()} />;
  const d = q.data!;
  const s = d.stages, inv = d.invitations;
  const counts = pipelineCounts([{ stages: s }]);
  const widest = Math.max(1, ...Object.values(counts));
  const waiting = s.invited + s.assessment_pending + s.in_progress;
  const undelivered = (inv.failed ?? 0) + (inv.not_set_up ?? 0);
  // Only what is really waiting for the recruiter; each line opens the list it talks about.
  const todo = [
    { n: s.applied, text: s.applied === 1 ? "candidate has not been invited" : "candidates have not been invited", to: "/admin/recruitment/candidates?stage=applied" },
    { n: undelivered, text: undelivered === 1 ? "candidate did not get their sign-in details by e-mail" : "candidates did not get their sign-in details by e-mail", to: "/admin/recruitment/invitations" },
    { n: s.evaluated, text: s.evaluated === 1 ? "result is waiting for your decision" : "results are waiting for your decision", to: "/admin/recruitment/candidates?stage=evaluated" },
    { n: d.interviews_scheduled, text: d.interviews_scheduled === 1 ? "interview is planned" : "interviews are planned", to: "/admin/recruitment/pipeline" },
  ].filter((t) => t.n > 0);
  return (
    <div className="space-y-5">
      <PageHeader title="Recruitment Dashboard" description="Open jobs, candidates and what needs you now." />
      <StatGrid>
        <StatCard icon={<Briefcase />} label="Open jobs" value={d.open_jobs} hint={`${d.jobs} in all`} />
        <StatCard icon={<Users />} label="Candidates" value={d.candidates} hint={`${d.new_applications} new in the last 7 days`} />
        <StatCard icon={<Hourglass />} label="Assessment not finished" value={waiting} hint={`${s.in_progress} in progress now`} />
        <StatCard icon={<UserCheck />} label="Shortlisted" value={s.shortlisted + s.interview} hint={`${s.hired} hired`} />
      </StatGrid>
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-5">
        <Card className="xl:col-span-3">
          <CardHeader title="Pipeline" description="Where every application stands"
            actions={<Link to="/admin/recruitment/pipeline" className="text-xs font-semibold text-accent-700 hover:underline">Open pipeline</Link>} />
          {!d.applications ? <EmptyState title="No applications yet" description="Add candidates to a job to start the pipeline." /> : (
            <ul className="space-y-3 p-5">
              {PIPELINE.map(({ label }) => (
                <li key={label} className="grid grid-cols-[92px_minmax(0,1fr)_36px] items-center gap-3 text-sm">
                  <span className="text-slate-600">{label}</span>
                  <span className="bar-track">{counts[label] > 0 && <span className="bar-fill" style={{ width: `${(counts[label] / widest) * 100}%` }} />}</span>
                  <span className={`text-right font-medium tabular-nums ${counts[label] ? "text-slate-900" : "text-slate-400"}`}>{counts[label]}</span>
                </li>
              ))}
            </ul>
          )}
        </Card>
        <Card className="xl:col-span-2">
          <CardHeader title="Needs your attention" />
          {!todo.length ? <EmptyState icon={<CheckCircle2 />} title="Nothing is waiting" description="New results and undelivered invitations appear here." /> : (
            <ul className="divide-y divide-slate-100">
              {todo.map((t) => (
                <li key={t.text}>
                  <Link to={t.to} className="flex items-center gap-3 px-5 py-3 text-sm text-slate-700 hover:bg-slate-50">
                    <b className="w-8 text-right text-base tabular-nums text-slate-900">{t.n}</b><span className="min-w-0 flex-1">{t.text}</span><ChevronRight className="h-4 w-4 text-slate-400" aria-hidden />
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
      <Card>
        <CardHeader title="Open jobs" description="Candidates for each job"
          actions={<Link to="/admin/recruitment/jobs" className="text-xs font-semibold text-accent-700 hover:underline">All jobs</Link>} />
        {!d.by_job.length ? <EmptyState icon={<Briefcase />} title="No open jobs" description="Create a job and choose the skills it needs." /> : (
          <ul className="divide-y divide-slate-100">
            {d.by_job.map((j) => (
              <li key={j.job_id}>
                <Link to={`/admin/recruitment/jobs/${j.job_id}`} className="flex items-center gap-3 px-5 py-3 text-sm hover:bg-slate-50">
                  <span className="min-w-0 flex-1 truncate font-medium text-slate-900">{j.job}</span>
                  <span className="text-slate-600">{j.applications} {j.applications === 1 ? "candidate" : "candidates"}</span>
                  <ChevronRight className="h-4 w-4 text-slate-400" aria-hidden />
                </Link>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
