/** Applicants of one job side by side, best result first. Comparing is for people to decide; nothing is automatic. */
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { Badge, Button, Dialog, EmptyState, ErrorBox, Loading } from "@/components/ui";
import { get, post } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { useAction } from "@/hooks/useApi";
import { downloadCsv } from "@/components/dashboard/csv";
import { InlineError } from "@/components/shared/organization";
import { pct } from "@/utils";
import { CompareDialog } from "./Compare";
import { RECRUITMENT_KEYS as INV, STAGE_LABELS, stageTone, type Job, type JobResults } from "./model";

export function ResultsTable({ jobId, jobTitle }: { jobId: number; jobTitle: string }) {
  const { can } = useAuth();
  const q = useQuery({ queryKey: ["recruitment", "results", jobId], queryFn: () => get<JobResults>(`/recruitment/jobs/${jobId}/results`) });
  const shortlist = useAction((id: number) => post(`/recruitment/applications/${id}/stage`, { stage: "shortlisted" }), { success: "Shortlisted", invalidate: INV });
  const rows = q.data?.candidates ?? [];
  const skills: string[] = Array.from(new Set(rows.flatMap((r) => [...r.skills.map((s) => s.skill), ...Object.keys(r.ratings)])));
  const manage = can("recruitment.manage");
  const [picked, setPicked] = useState<number[]>([]);
  const [comparing, setComparing] = useState(false);
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} onRetry={() => q.refetch()} />;
  if (!rows.length) return <EmptyState title="No applicants yet" description="Add candidates to this job first." />;
  const exportCsv = () => downloadCsv(`${jobTitle} results`, rows.map((r) => ({
    Candidate: r.candidate, "E-mail": r.email, Stage: STAGE_LABELS[r.stage] ?? r.stage, "Score %": r.percentage,
    ...Object.fromEntries(skills.map((s) => [`${s} %`, r.skills.find((x) => x.skill === s)?.percent ?? null])),
    ...Object.fromEntries(skills.map((s) => [`${s} rating (1-5)`, r.ratings[s] ?? null])),
    "Reviewer notes": r.reviews.map((x) => [x.reviewer, x.recommendation, x.comment].filter(Boolean).join(": ")).join(" | "),
  })));
  return (
    <>
      <div className="mb-2 flex flex-wrap items-center justify-end gap-2">
        <span className="mr-auto text-xs text-slate-500">{picked.length ? `${picked.length} chosen` : "Tick two to four candidates to compare them"}</span>
        <Button size="sm" variant="secondary" disabled={picked.length < 2} onClick={() => setComparing(true)}>Compare</Button>
        <Button size="sm" variant="secondary" onClick={exportCsv}><Download className="h-3.5 w-3.5" /> Export CSV</Button></div>
      <div className="overflow-x-auto rounded-xl border border-slate-200">
        <table className="w-full text-sm">
          <thead><tr className="bg-slate-50 text-left text-xs text-slate-500">
            <th scope="col" className="py-2 pl-3"><span className="sr-only">Compare</span></th><th scope="col" className="px-3 py-2 font-medium">Candidate</th><th scope="col" className="px-3 py-2 font-medium">Stage</th><th scope="col" className="px-3 py-2 text-right font-medium">Score</th>
            {skills.map((s) => <th scope="col" key={s} className="px-3 py-2 text-right font-medium">{s}</th>)}
            <th scope="col" className="px-3 py-2 font-medium">Reviewer notes</th>
            {manage && <th scope="col" className="px-3 py-2"><span className="sr-only">Shortlist</span></th>}</tr></thead>
          <tbody className="divide-y divide-slate-100">
            {rows.map((r) => (
              <tr key={r.application_id}>
                <td className="py-2 pl-3"><input type="checkbox" className="h-4 w-4 accent-[var(--brand)]" aria-label={`Compare ${r.candidate}`} checked={picked.includes(r.application_id)} disabled={!picked.includes(r.application_id) && picked.length >= 4}
                  onChange={(e) => setPicked((x) => (e.target.checked ? [...x, r.application_id] : x.filter((i) => i !== r.application_id)))} /></td>
                <td className="px-3 py-2"><div className="font-medium text-slate-900">{r.candidate}</div><div className="text-xs text-slate-500">{r.email}</div></td>
                <td className="px-3 py-2"><Badge tone={stageTone(r.stage)}>{STAGE_LABELS[r.stage] ?? r.stage}</Badge></td>
                <td className="figure px-3 py-2 text-right font-semibold text-slate-900">{r.percentage == null ? "—" : pct(r.percentage)}</td>
                {skills.map((s) => { const v = r.skills.find((x) => x.skill === s); return <td key={s} className="figure px-3 py-2 text-right text-slate-700">{v?.percent == null ? "—" : pct(v.percent)}
                  {r.ratings[s] != null && <span className="block text-[11px] text-slate-500">rated {r.ratings[s]}/5</span>}</td>; })}
                <td className="max-w-xs px-3 py-2 text-xs text-slate-600">{r.reviews.length ? r.reviews.map((x, i) => (
                  <p key={i} className="line-clamp-2"><b className="text-slate-800">{x.reviewer ?? "Reviewer"}</b>{x.recommendation ? ` (${x.recommendation})` : ""}{x.comment ? `: ${x.comment}` : ""}</p>)) : "—"}</td>
                {manage && <td className="px-3 py-2 text-right">{r.next_stages.includes("shortlisted") && (
                  <Button size="sm" variant="secondary" loading={shortlist.isPending && shortlist.variables === r.application_id} onClick={() => shortlist.mutate(r.application_id)}>Shortlist</Button>)}</td>}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <InlineError error={shortlist.error} />
      <CompareDialog rows={comparing ? rows.filter((r) => picked.includes(r.application_id)) : []} onClose={() => setComparing(false)} />
    </>
  );
}

export function ResultsDialog({ job, onClose }: { job: Job | null; onClose: () => void }) {
  return (
    <Dialog open={!!job} onOpenChange={(o) => !o && onClose()} title={`Results · ${job?.title ?? ""}`} wide
      description="Every applicant of this job on the same assessment, best first. Scores inform a decision; they do not make it."
      footer={<Button variant="secondary" onClick={onClose}>Close</Button>}>
      {job && <ResultsTable jobId={job.id} jobTitle={job.title} />}
    </Dialog>
  );
}
