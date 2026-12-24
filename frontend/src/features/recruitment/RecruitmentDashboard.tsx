/**
 * Recruitment dashboard: job openings, candidates and where applications stand. Figures come from recruitment
 * records only; external candidates are never counted as employees.
 */
import { useQuery } from "@tanstack/react-query";
import { Briefcase, CheckCircle2, ChevronRight, ClipboardList, Hourglass, Plus, UserCheck, UserPlus, Users } from "lucide-react";
import { Link } from "react-router-dom";
import { ChartCard, Hero3D, KpiTile } from "@/components/dashboard";
import { Button, Card, CardHeader, EmptyState, ErrorBox, Loading } from "@/components/ui";
import { useAuth } from "@/contexts/AuthContext";
import { PeriodBars, StatusSplit, type Series } from "@/features/dashboard/charts";
import { get } from "@/services/api-client";
import { PIPELINE, pipelineCounts, type Dashboard } from "./model";

const WEEKLY: Series[] = [{ key: "applied", label: "Applied", tone: "open" }, { key: "assessed", label: "Finished the assessment", tone: "good" }];

export default function RecruitmentDashboard() {
  const { can } = useAuth();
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
    { n: d.resumes.details, text: d.resumes.details === 1 ? "resume has no name or e-mail address" : "resumes have no name or e-mail address", to: "/admin/recruitment/resumes?state=details" },
    { n: d.resumes.confirm, text: d.resumes.confirm === 1 ? "resume is ready for you to confirm" : "resumes are ready for you to confirm", to: "/admin/recruitment/resumes?state=confirm" },
    { n: d.resumes.review, text: d.resumes.review === 1 ? "resume has skills to check" : "resumes have skills to check", to: "/admin/recruitment/resumes?state=review" },
    { n: s.applied, text: s.applied === 1 ? "candidate has not been invited" : "candidates have not been invited", to: "/admin/recruitment/candidates?stage=applied" },
    { n: undelivered, text: undelivered === 1 ? "candidate did not get their sign-in details by e-mail" : "candidates did not get their sign-in details by e-mail", to: "/admin/recruitment/invitations" },
    { n: s.evaluated, text: s.evaluated === 1 ? "result is waiting for your decision" : "results are waiting for your decision", to: "/admin/recruitment/candidates?stage=evaluated" },
    { n: d.interviews_scheduled, text: d.interviews_scheduled === 1 ? "interview is planned" : "interviews are planned", to: "/admin/recruitment/pipeline" },
  ].filter((t) => t.n > 0);
  return (
    <div className="space-y-5">
      <Hero3D inPage title={todo.length ? `${todo[0].n} ${todo[0].text}` : d.open_jobs ? "Nothing is waiting for you" : "Create a job to start hiring"}
        ring={{ value: inv.generated ? Math.round((inv.used / inv.generated) * 100) : null, label: "invited candidates signed in" }}
        facts={[{ label: "new in 7 days", value: d.new_applications, to: "/admin/recruitment/candidates" }, { label: "to decide", value: s.evaluated, to: "/admin/recruitment/candidates?stage=evaluated" }]}
        actions={can("recruitment.manage") && (d.open_jobs
          ? <><Button variant="secondary" asChild><Link to="/admin/recruitment/jobs?new=1"><Plus aria-hidden className="h-4 w-4" /> Create job</Link></Button>
            <Button asChild><Link to="/admin/recruitment/resumes?upload=1"><UserPlus aria-hidden className="h-4 w-4" /> Add candidates</Link></Button></>
          : <Button asChild><Link to="/admin/recruitment/jobs?new=1"><Plus aria-hidden className="h-4 w-4" /> Create job</Link></Button>)} />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5">
        <KpiTile tone="indigo" icon={<Briefcase />} label="Open jobs" value={d.open_jobs} hint={`${d.jobs} in all`} href="/admin/recruitment/jobs" />
        <KpiTile tone="indigo" icon={<Users />} label="Candidates" value={d.candidates} hint={`${d.applications} applications`} href="/admin/recruitment/candidates" />
        <KpiTile tone="indigo" icon={<ClipboardList />} label="Assessments open" value={d.assessments.open} hint={`${d.assessments.upcoming} still to come`} href="/admin/recruitment/exams" />
        <KpiTile tone="indigo" icon={<Hourglass />} label="Not finished yet" value={waiting} hint={`${s.in_progress} being taken now`} href="/admin/recruitment/invitations" />
        <KpiTile tone="indigo" icon={<UserCheck />} label="Shortlisted" value={s.shortlisted + s.interview} hint={`${s.hired} hired`} href="/admin/recruitment/evaluation" />
      </div>
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-4">
        <ChartCard className="xl:col-span-2" title="Applications and assessments" subtitle={`Each week, last ${d.weeks.length} weeks`} empty={!d.weeks.some((w) => w.applied || w.assessed)} emptyText="Appears with the first candidate."
          csv={{ name: "recruitment-weeks", rows: d.weeks.map((w) => ({ week_start: w.start, applied: w.applied, assessed: w.assessed })) }}>
          <PeriodBars data={d.weeks} series={WEEKLY} label="Applications and finished assessments by week" />
        </ChartCard>
        <ChartCard title="Resumes" subtitle={`${d.resumes.all} uploaded`} empty={!d.resumes.all} emptyText="Appears with the first resume."
          actions={<Link to="/admin/recruitment/resumes" className="text-xs font-semibold text-accent-700 hover:underline">All resumes</Link>}>
          <StatusSplit label="Resumes by status" parts={[{ label: "Ready", value: d.resumes.ready, tone: "good" }, { label: "Being read", value: d.resumes.reading, tone: "open" }, { label: "To confirm", value: d.resumes.confirm, tone: "look" },
            { label: "Skills to check", value: d.resumes.review, tone: "look" }, { label: "Details missing", value: d.resumes.details, tone: "look" }]} />
        </ChartCard>
        <ChartCard title="E-mail addresses" subtitle="Found in the resumes" empty={!d.emails || !Object.values(d.emails).some(Boolean)} emptyText="Appears with the first resume.">
          {d.emails && <StatusSplit label="E-mail addresses by status" parts={[{ label: "Confirmed", value: d.emails.confirmed, tone: "good" }, { label: "One found", value: d.emails.found, tone: "open" },
            { label: "Several, choose one", value: d.emails.several, tone: "look" }, { label: "E-mail required", value: d.emails.missing, tone: "look" }]} />}
        </ChartCard>
      </div>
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
