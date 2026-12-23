/** Two to four candidates side by side: marks, reviewers' ratings, interviews and notes. A person decides. */
import { Badge, Button, Dialog } from "@/components/ui";
import { pct } from "@/utils";
import { INTERVIEW_OUTCOME, INTERVIEW_STATUS, STAGE_LABELS, stageTone, type JobResults } from "./model";

type Row = JobResults["candidates"][number];

export function CompareDialog({ rows, onClose }: { rows: Row[]; onClose: () => void }) {
  const skills = Array.from(new Set(rows.flatMap((r) => [...r.skills.map((s) => s.skill), ...Object.keys(r.ratings)]))).sort((a, b) => a.localeCompare(b));
  const line = (label: string, cell: (r: Row) => React.ReactNode) => (
    <tr key={label}><th scope="row" className="bg-slate-50 px-3 py-2 text-left text-xs font-medium text-slate-500">{label}</th>{rows.map((r) => <td key={r.application_id} className="px-3 py-2 align-top text-slate-800">{cell(r)}</td>)}</tr>);
  return (
    <Dialog open={rows.length > 0} onOpenChange={(o) => !o && onClose()} title="Compare candidates" wide description="Marks and people's judgement are kept apart. Nothing here decides for you."
      footer={<Button variant="secondary" onClick={onClose}>Close</Button>}>
      <div className="overflow-x-auto rounded-xl border border-slate-200">
        <table className="w-full min-w-[520px] text-sm">
          <thead><tr><td className="bg-slate-50" />{rows.map((r) => <th scope="col" key={r.application_id} className="px-3 py-2 text-left font-semibold text-slate-900">{r.candidate}</th>)}</tr></thead>
          <tbody className="divide-y divide-slate-100">
            {line("Stage", (r) => <Badge tone={stageTone(r.stage)}>{STAGE_LABELS[r.stage] ?? r.stage}</Badge>)}
            {line("Exam score", (r) => <b className="figure">{r.percentage == null ? "—" : pct(r.percentage)}</b>)}
            {skills.map((s) => line(s, (r) => {
              const mark = r.skills.find((x) => x.skill === s)?.percent;
              return <span className="figure">{mark == null ? "—" : pct(mark)} <span className="text-xs text-slate-500">· rated {r.ratings[s] == null ? "—" : `${r.ratings[s]} / 5`}</span></span>;
            }))}
            {line("Latest interview", (r) => r.interview ? `${r.interview.title}: ${r.interview.outcome ? INTERVIEW_OUTCOME[r.interview.outcome] : INTERVIEW_STATUS[r.interview.status]}` : "—")}
            {line("Notes", (r) => r.reviews.length ? r.reviews.map((x, i) => <p key={i} className="text-xs text-slate-600"><b className="text-slate-800">{x.reviewer ?? "Reviewer"}</b>{x.recommendation ? ` (${x.recommendation})` : ""}{x.comment ? `: ${x.comment}` : ""}</p>) : "—")}
          </tbody>
        </table>
      </div>
    </Dialog>
  );
}
