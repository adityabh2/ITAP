/** Results of one job's candidates: marks per skill, reviewers' ratings beside them, and a side-by-side comparison. */
import { useQuery } from "@tanstack/react-query";
import { Award } from "lucide-react";
import { useSearchParams } from "react-router-dom";
import { Card, EmptyState, ErrorBox, Loading, PageHeader, Select } from "@/components/ui";
import { get } from "@/services/api-client";
import { ResultsTable } from "./ResultsDialog";
import type { Job } from "./model";

export default function RecruitmentResults() {
  const [params, setParams] = useSearchParams();
  const jobs = useQuery({ queryKey: ["recruitment", "jobs", ""], queryFn: () => get<Job[]>("/recruitment/jobs") });
  const list = (jobs.data ?? []).filter((j) => j.applications > 0);
  const job = list.find((j) => String(j.id) === params.get("job_id")) ?? list[0];
  return (
    <div>
      <PageHeader title="Results" description="Marks come from the assessment; ratings and notes come from people. Neither decides on its own." />
      {jobs.isLoading ? <Loading /> : jobs.error ? <ErrorBox error={jobs.error} onRetry={() => jobs.refetch()} /> : !job ? (
        <Card><EmptyState icon={<Award />} title="No results yet" description="Add candidates to a job and create its assessment. Their results are listed here." /></Card>
      ) : (
        <Card className="p-4">
          <Select className="mb-3 w-full sm:w-80" value={String(job.id)} aria-label="Job opening" onChange={(e) => setParams({ job_id: e.target.value }, { replace: true })}>
            {list.map((j) => <option key={j.id} value={j.id}>{j.title} ({j.applications})</option>)}</Select>
          <ResultsTable key={job.id} jobId={job.id} jobTitle={job.title} />
        </Card>
      )}
    </div>
  );
}
