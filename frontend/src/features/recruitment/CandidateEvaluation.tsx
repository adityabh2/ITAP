/** Evaluated candidates of one job side by side: test result, resume fit and people's ratings, each in its own column. A person decides; nothing is preselected. */
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ListChecks } from "lucide-react";
import { Link, useSearchParams } from "react-router-dom";
import { Badge, Button, Card, ConfirmButton, EmptyState, ErrorBox, Loading, PageHeader, Select, TBody, THead, Table, Td, Th } from "@/components/ui";
import { InlineError } from "@/components/shared/organization";
import { useAuth } from "@/contexts/AuthContext";
import { useAction } from "@/hooks/useApi";
import { get, post } from "@/services/api-client";
import { pct } from "@/utils";
import { CompareDialog } from "./Compare";
import { RECRUITMENT_KEYS, STAGE_LABELS, stageTone, type Job, type JobResults, type JobResume } from "./model";

const DECIDE = ["submitted", "evaluated", "shortlisted"];
const average = (r: Record<string, number>) => { const v = Object.values(r); return v.length ? v.reduce((a, b) => a + b, 0) / v.length : null; };

/** Which remark is still to be written: after the exam once it was taken, and after the latest interview once it was held. */
function RemarkState({ r }: { r: JobResults["candidates"][number] }) {
  const has = (about: string) => r.reviews.some((x) => x.about === about);
  const missing = [(r.percentage != null || r.stage === "submitted") && !has("exam") && "Exam", r.interview?.status === "completed" && !has("interview") && "Interview"].filter(Boolean);
  if (missing.length) return <Badge tone="amber">{missing.join(" and ")} missing</Badge>;
  return <span className="text-slate-600">{r.reviews.length || "None"}</span>;
}

export default function CandidateEvaluation() {
  const { can } = useAuth();
  const manage = can("recruitment.manage");
  const [params, setParams] = useSearchParams();
  const [picked, setPicked] = useState<number[]>([]);
  const [comparing, setComparing] = useState(false);
  const jobs = useQuery({ queryKey: ["recruitment", "jobs", ""], queryFn: () => get<Job[]>("/recruitment/jobs") });
  const waiting = (j: Job) => DECIDE.reduce((n, s) => n + (j.stages[s] ?? 0), 0);
  const list = (jobs.data ?? []).filter((j) => waiting(j) > 0);
  const job = list.find((j) => String(j.id) === params.get("job_id")) ?? list[0];
  const results = useQuery({ queryKey: ["recruitment", "results", job?.id], queryFn: () => get<JobResults>(`/recruitment/jobs/${job!.id}/results`), enabled: !!job });
  const resumes = useQuery({ queryKey: ["recruitment", "resumes", job?.id], queryFn: () => get<{ resumes: JobResume[] }>(`/recruitment/jobs/${job!.id}/resumes`), enabled: !!job });
  const fit = new Map((resumes.data?.resumes ?? []).map((r) => [r.application_id, r.match?.percent ?? null]));
  const rows = (results.data?.candidates ?? []).filter((c) => DECIDE.includes(c.stage));
  const chosen = rows.filter((r) => picked.includes(r.application_id));
  // One after another: each decision is written to that person's own history, and one refusal does not undo the rest.
  const move = useAction(async ({ stage, who }: { stage: string; who: typeof rows }) => {
    const refused: string[] = [];
    for (const r of who) await post(`/recruitment/applications/${r.application_id}/stage`, { stage }).catch((e: Error) => { refused.push(`${r.candidate}: ${e.message}`); });
    if (refused.length) throw new Error(refused.join(" "));
  }, { invalidate: RECRUITMENT_KEYS, success: "Saved", onSuccess: () => setPicked([]) });
  const able = (stage: string) => chosen.length > 0 && chosen.every((r) => r.next_stages.includes(stage));
  if (jobs.isLoading) return <Loading />;
  if (jobs.error) return <ErrorBox error={jobs.error} onRetry={() => jobs.refetch()} />;
  return (
    <div>
      <PageHeader title="Candidate Evaluation" />
      {!job ? <Card><EmptyState icon={<ListChecks />} title="Nobody to decide on yet" description="Candidates appear here once they finish their assessment." action={manage ? <Button asChild><Link to="/admin/recruitment/create">Create assessment</Link></Button> : undefined} /></Card> : (
        <>
          <div className="mb-4 flex flex-wrap items-center gap-2">
            <Select className="w-full sm:w-80" aria-label="Job" value={String(job.id)} onChange={(e) => { setPicked([]); setParams({ job_id: e.target.value }, { replace: true }); }}>{list.map((j) => <option key={j.id} value={j.id}>{j.title} ({waiting(j)})</option>)}</Select>
            <span className="flex-1 text-sm text-slate-500">{chosen.length ? `${chosen.length} chosen` : "Choose candidates to compare or decide"}</span>
            <Button variant="secondary" disabled={chosen.length < 2 || chosen.length > 4} onClick={() => setComparing(true)}>Compare</Button>
            {manage && <ConfirmButton size="md" title="Reject the chosen candidates?" confirmLabel="Reject" disabled={!able("rejected") || move.isPending} message={`${chosen.map((r) => r.candidate).join(", ")} will be marked as rejected. You can see this in their history.`} onConfirm={() => move.mutate({ stage: "rejected", who: chosen })}>Reject</ConfirmButton>}
            {manage && <Button disabled={!able("shortlisted")} loading={move.isPending} onClick={() => move.mutate({ stage: "shortlisted", who: chosen })}>Shortlist</Button>}
          </div>
          <InlineError error={move.error} />
          <Card>
            {results.isLoading ? <Loading /> : results.error ? <div className="p-4"><ErrorBox error={results.error} onRetry={() => results.refetch()} /></div> : (
              <Table>
                <THead><Th className="w-10"><span className="sr-only">Choose</span></Th><Th>Candidate</Th><Th>Stage</Th><Th className="text-right">Assessment</Th><Th className="text-right">Resume match</Th><Th className="text-right">Reviewers</Th><Th>Interview</Th><Th>Remarks</Th></THead>
                <TBody>{rows.map((r) => {
                  const rated = average(r.ratings), match = fit.get(r.application_id);
                  return (
                    <tr key={r.application_id}>
                      <Td><input type="checkbox" className="h-4 w-4 accent-[var(--brand)]" aria-label={`Choose ${r.candidate}`} checked={picked.includes(r.application_id)} onChange={(e) => setPicked((x) => (e.target.checked ? [...x, r.application_id] : x.filter((i) => i !== r.application_id)))} /></Td>
                      <Td><Link to={`/admin/recruitment/candidates?application=${r.application_id}`} className="font-medium text-slate-900 hover:text-accent-700">{r.candidate}</Link><span className="block text-xs text-slate-500">{r.email}</span></Td>
                      <Td><Badge tone={stageTone(r.stage)}>{STAGE_LABELS[r.stage] ?? r.stage}</Badge></Td>
                      <Td className="figure text-right font-semibold text-slate-900">{r.percentage == null ? "Not marked" : pct(r.percentage)}</Td>
                      <Td className="figure text-right">{match == null ? "No resume" : `${match}%`}</Td>
                      <Td className="figure text-right">{rated == null ? "Not rated" : `${rated.toFixed(1)} of 5`}</Td>
                      <Td className="text-slate-600">{r.interview?.title ?? "None"}</Td>
                      <Td><RemarkState r={r} /></Td>
                    </tr>);
                })}</TBody>
              </Table>
            )}
          </Card>
          <CompareDialog rows={comparing ? chosen : []} onClose={() => setComparing(false)} />
        </>
      )}
    </div>
  );
}
