/** Applicants of one job side by side, best result first. Comparing is for people to decide; nothing is automatic. */
import { useQuery } from "@tanstack/react-query";
import { Badge, Button, Dialog, EmptyState, ErrorBox, Loading } from "@/components/ui";
import { get } from "@/services/api-client";
import { pct } from "@/utils";
import { STAGE_LABELS, stageTone, type Job, type JobResults } from "./model";

export function ResultsDialog({ job, onClose }: { job: Job | null; onClose: () => void }) {
  const q = useQuery({ queryKey: ["recruitment", "results", job?.id], queryFn: () => get<JobResults>(`/recruitment/jobs/${job?.id}/results`), enabled: !!job });
  const rows = q.data?.candidates ?? [];
  const skills: string[] = Array.from(new Set(rows.flatMap((r) => r.skills.map((s) => s.skill))));
  return (
    <Dialog open={!!job} onOpenChange={(o) => !o && onClose()} title={`Results · ${job?.title ?? ""}`} wide
      description="Every applicant of this job on the same assessment, best first. Scores inform a decision; they do not make it."
      footer={<Button variant="secondary" onClick={onClose}>Close</Button>}>
      {q.isLoading ? <Loading /> : q.error ? <ErrorBox error={q.error} /> : !rows.length ? <EmptyState title="No applicants yet" description="Add candidates to this job first." /> : (
        <div className="overflow-x-auto rounded-xl border border-slate-200">
          <table className="w-full text-sm">
            <thead><tr className="bg-slate-50 text-left text-xs text-slate-500">
              <th className="px-3 py-2 font-medium">Candidate</th><th className="px-3 py-2 font-medium">Stage</th><th className="px-3 py-2 text-right font-medium">Score</th>
              {skills.map((s) => <th key={s} className="px-3 py-2 text-right font-medium">{s}</th>)}</tr></thead>
            <tbody className="divide-y divide-slate-100">
              {rows.map((r) => (
                <tr key={r.application_id}>
                  <td className="px-3 py-2"><div className="font-medium text-slate-900">{r.candidate}</div><div className="text-xs text-slate-500">{r.email}</div></td>
                  <td className="px-3 py-2"><Badge tone={stageTone(r.stage)}>{STAGE_LABELS[r.stage] ?? r.stage}</Badge></td>
                  <td className="figure px-3 py-2 text-right font-semibold text-slate-900">{r.percentage == null ? "—" : pct(r.percentage)}</td>
                  {skills.map((s) => { const v = r.skills.find((x) => x.skill === s); return <td key={s} className="figure px-3 py-2 text-right text-slate-700">{v?.percent == null ? "—" : pct(v.percent)}</td>; })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Dialog>
  );
}
