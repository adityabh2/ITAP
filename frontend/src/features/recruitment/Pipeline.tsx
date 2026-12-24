/**
 * The hiring pipeline as columns. Column totals come from the server's counts per job, so they stay right even when
 * only the newest applications are drawn. A move is a person's decision and only allowed stages are offered.
 */
import { useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { KanbanSquare } from "lucide-react";
import { Link } from "react-router-dom";
import { Badge, Button, Card, EmptyState, ErrorBox, Loading, PageHeader, Select } from "@/components/ui";
import { get, post, qs } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { cn } from "@/utils";
import { useAction } from "@/hooks/useApi";
import { InlineError } from "@/components/shared/organization";
import { PIPELINE, RECRUITMENT_KEYS as INV, STAGE_LABELS, pipelineCounts, stageTone, type Application, type Job } from "./model";

const SHOWN = 200;

export default function Pipeline() {
  const { can } = useAuth();
  const manage = can("recruitment.manage");
  const [jobId, setJobId] = useState("");
  const jobs = useQuery({ queryKey: ["recruitment", "jobs", ""], queryFn: () => get<Job[]>("/recruitment/jobs") });
  const list = useQuery({ queryKey: ["recruitment", "applications", "pipeline", jobId], placeholderData: keepPreviousData,
    queryFn: () => get<{ items: Application[]; total: number }>(`/recruitment/applications${qs({ page: 1, page_size: SHOWN, job_id: jobId || undefined })}`) });
  const move = useAction(({ id, to }: { id: number; to: string }) => post(`/recruitment/applications/${id}/stage`, { stage: to }), {
    success: "Candidate moved", invalidate: INV });
  const counts = pipelineCounts((jobs.data ?? []).filter((j) => !jobId || String(j.id) === jobId));
  const items = list.data?.items ?? [];
  const error = list.error ?? jobs.error;
  return (
    <div>
      <PageHeader title="Pipeline" description="Where every application stands. Exam stages move by themselves; the decisions after the exam are yours." />
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <Select className="w-full sm:w-72" value={jobId} onChange={(e) => setJobId(e.target.value)} aria-label="Job opening">
          <option value="">All job openings</option>{jobs.data?.map((j) => <option key={j.id} value={j.id}>{j.title}</option>)}
        </Select>
        {(list.data?.total ?? 0) > SHOWN && <p className="text-xs text-slate-500">Showing the {SHOWN} newest of {list.data!.total} applications. Choose a job, or open Candidates to page through everyone.</p>}
      </div>
      <InlineError error={move.error} />
      {list.isLoading || jobs.isLoading ? <Loading /> : error ? <ErrorBox error={error} onRetry={() => { list.refetch(); jobs.refetch(); }} /> : !items.length ? (
        <Card><EmptyState icon={<KanbanSquare />} title="No applications yet" description="Add candidates to a job opening to start the pipeline."
          action={<Button asChild><Link to="/admin/recruitment/jobs">Open jobs</Link></Button>} /></Card>
      ) : (
        <div className="flex gap-3 overflow-x-auto pb-3" tabIndex={0} role="region" aria-label="Hiring pipeline">
          {PIPELINE.map((col) => {
            const here = items.filter((a) => (col.stages as readonly string[]).includes(a.stage));
            return (
              <section key={col.label} aria-label={`${col.label}, ${counts[col.label]}`} className={cn("shrink-0 rounded-xl border border-slate-200 bg-slate-50/70", counts[col.label] ? "min-w-[210px] flex-1" : "w-28")}>
                <h2 className="flex items-center justify-between px-3 py-2.5 text-sm font-semibold text-slate-900">{col.label}<span className="figure text-xs text-slate-500">{counts[col.label]}</span></h2>
                <ul className="max-h-[62vh] space-y-2 overflow-y-auto px-2 pb-2">
                  {here.map((a) => (
                    <li key={a.id} className="rounded-lg border border-slate-200 bg-white p-3">
                      <Link to={`/admin/recruitment/candidates?application=${a.id}`} className="block truncate text-sm font-medium text-slate-900 hover:text-accent-700">{a.candidate}</Link>
                      <p className="truncate text-xs text-slate-500">{a.job}</p>
                      {col.stages.length > 1 && <div className="mt-1.5"><Badge tone={stageTone(a.stage)}>{STAGE_LABELS[a.stage] ?? a.stage}</Badge></div>}
                      {manage && a.next_stages.length > 0 && (
                        <Select className="mt-2" value="" aria-label={`Move ${a.candidate}`} disabled={move.isPending} onChange={(e) => e.target.value && move.mutate({ id: a.id, to: e.target.value })}>
                          <option value="">Move to…</option>{a.next_stages.map((s) => <option key={s} value={s}>{STAGE_LABELS[s] ?? s}</option>)}
                        </Select>
                      )}
                    </li>
                  ))}
                  {!here.length && <li className="px-1 py-3 text-xs text-slate-400">{counts[col.label] ? "Older applications: open Candidates" : "Nobody here"}</li>}
                </ul>
              </section>
            );
          })}
        </div>
      )}
    </div>
  );
}
