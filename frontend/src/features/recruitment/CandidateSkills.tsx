/** What is known about each skill a job asks for, per candidate. Three sources that are never mixed: the resume, the examination and people's ratings. */
import { useQuery } from "@tanstack/react-query";
import { Check, Minus, Target } from "lucide-react";
import { Link, useSearchParams } from "react-router-dom";
import { Button, Card, EmptyState, ErrorBox, Loading, PageHeader, Select } from "@/components/ui";
import { get } from "@/services/api-client";
import { downloadCsv } from "@/components/dashboard/csv";
import { skillMatrix, type Job, type JobResults, type JobResume } from "./model";

export default function CandidateSkills() {
  const [params, setParams] = useSearchParams();
  const jobs = useQuery({ queryKey: ["recruitment", "jobs", ""], queryFn: () => get<Job[]>("/recruitment/jobs") });
  const list = (jobs.data ?? []).filter((j) => j.applications > 0 && j.skills.length > 0);
  const job = list.find((j) => String(j.id) === params.get("job_id")) ?? list[0];
  const results = useQuery({ queryKey: ["recruitment", "results", job?.id], queryFn: () => get<JobResults>(`/recruitment/jobs/${job!.id}/results`), enabled: !!job });
  const resumes = useQuery({ queryKey: ["recruitment", "resumes", job?.id], queryFn: () => get<{ resumes: JobResume[] }>(`/recruitment/jobs/${job!.id}/resumes`), enabled: !!job });
  if (jobs.isLoading) return <Loading />;
  if (jobs.error) return <ErrorBox error={jobs.error} onRetry={() => jobs.refetch()} />;
  if (!job) return <div><PageHeader title="Candidate Skills" /><Card><EmptyState icon={<Target />} title="No candidates to show yet" description="Give a job its required skills and add candidates. Their skills are compared here." action={<Button asChild><Link to="/admin/recruitment/jobs">Open jobs</Link></Button>} /></Card></div>;
  const rows = skillMatrix(job, results.data?.candidates ?? [], resumes.data?.resumes ?? []);
  return (
    <div>
      <PageHeader title="Candidate Skills" actions={rows.length > 0 && <Button variant="secondary" onClick={() => downloadCsv(`candidate-skills-${job.id}`, rows.map((r) => ({ Candidate: r.candidate, ...Object.fromEntries(r.cells.flatMap((c) => [[`${c.skill}: resume`, c.resume == null ? "No resume" : c.resume ? "Yes" : "No"], [`${c.skill}: examination %`, c.percent], [`${c.skill}: rating of 5`, c.rating]])) })))}>Export</Button>} />
      <div className="mb-4 flex flex-wrap items-center gap-x-5 gap-y-3">
        <Select className="w-full sm:w-80" aria-label="Job" value={String(job.id)} onChange={(e) => setParams({ job_id: e.target.value }, { replace: true })}>{list.map((j) => <option key={j.id} value={j.id}>{j.title} ({j.applications})</option>)}</Select>
        <p className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-slate-600"><span className="inline-flex items-center gap-1"><Check aria-hidden className="h-3.5 w-3.5 text-emerald-600" /> In the resume</span><span><b className="tabular-nums text-slate-900">72%</b> in the examination</span><span><b className="tabular-nums text-slate-900">4/5</b> rated by reviewers</span></p>
      </div>
      <Card>
        {results.isLoading || resumes.isLoading ? <Loading /> : results.error || resumes.error ? <div className="p-4"><ErrorBox error={results.error ?? resumes.error} /></div> : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[40rem] border-separate border-spacing-0 text-sm">
              <thead><tr><th scope="col" className="sticky left-0 z-10 bg-white px-5 py-3 text-left font-medium text-slate-600">Candidate</th>
                {job.skills.map((s) => <th key={s.skill_id} scope="col" className="px-2 py-3 text-left align-bottom font-medium text-slate-900">{s.skill}<span className="block text-xs font-normal text-slate-500">{s.importance === "required" ? "Required" : "Preferred"}</span></th>)}</tr></thead>
              <tbody>{rows.map((r) => (
                <tr key={r.application_id}>
                  <th scope="row" className="sticky left-0 z-10 border-t border-slate-100 bg-white px-5 py-2 text-left font-medium"><Link className="text-slate-900 hover:text-accent-700" to={`/admin/recruitment/candidates?application=${r.application_id}`}>{r.candidate}</Link></th>
                  {r.cells.map((c) => (
                    <td key={c.skill} className="border-t border-slate-100 p-1">
                      <div className="skill-cell" style={c.percent == null ? undefined : { ["--fill" as string]: `${c.percent}%` }}>
                        <b className="tabular-nums text-slate-900">{c.percent == null ? <span className="text-xs font-normal text-slate-500">Not tested</span> : `${Math.round(c.percent)}%`}</b>
                        <span className="flex items-center gap-2 text-xs text-slate-600">
                          {c.resume == null ? "No resume" : c.resume ? <span title={c.evidence ?? undefined} className="inline-flex items-center"><Check aria-hidden className="h-3.5 w-3.5 text-emerald-600" /><span className="sr-only">In the resume</span></span> : <span className="inline-flex items-center"><Minus aria-hidden className="h-3.5 w-3.5 text-slate-400" /><span className="sr-only">Not in the resume</span></span>}
                          {c.rating != null && <span className="tabular-nums">{c.rating}/5</span>}</span>
                      </div>
                    </td>))}
                </tr>))}</tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}
