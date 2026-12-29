/** Where a job's candidates are, as a line from Applied to Hired that fills up to the furthest person, and one seat per opening. */
import type { CSSProperties } from "react";
import { Check } from "lucide-react";
import { CountUp } from "@/components/ui";
import { PIPELINE, pipelineCounts, type Job } from "./model";

type Stop = { label: string; n: number };
/** The card shows five stops; the job's own page shows every step. "Left" is not on the way to being hired, so it stands apart. */
export function stopsOf(job: Pick<Job, "stages">, full = false): { stops: Stop[]; left: number } {
  const c = pipelineCounts([job]);
  const way = PIPELINE.map((p) => p.label).filter((l) => l !== "Left").map((label) => ({ label, n: c[label] }));
  if (full) return { stops: way, left: c.Left };
  return { stops: [{ label: "Applied", n: c.Applied + c.Invited }, { label: "Exam", n: c["In progress"] + c.Submitted + c.Evaluated }, ...way.slice(5)], left: c.Left };
}

export function HiringTrack({ job, full = false }: { job: Pick<Job, "stages" | "title">; full?: boolean }) {
  const { stops, left } = stopsOf(job, full);
  const furthest = stops.reduce((at, s, i) => (s.n > 0 ? i : at), -1);
  const gone = furthest < 0 ? 0 : furthest / (stops.length - 1);
  return (
    <div className="track-wrap">
      <ol className="track" data-full={full || undefined} style={{ "--stops": stops.length, "--gone": gone } as CSSProperties} aria-label={`Candidates of ${job.title} by step`}>
        {stops.map((s, i) => (
          <li key={s.label} data-here={s.n > 0 || undefined} data-passed={i <= furthest || undefined} style={{ "--i": i } as CSSProperties}>
            <span className="track-dot">{s.n > 0 ? <CountUp value={s.n} /> : <span className="sr-only">0</span>}</span>
            <span className="track-label">{s.label}</span>
          </li>
        ))}
      </ol>
      {full && left > 0 && <p className="mt-3 text-xs text-slate-500">{left} {left === 1 ? "person has" : "people have"} left the process: rejected, withdrawn or closed.</p>}
    </div>
  );
}

const SHOWN = 8;
export function Seats({ job }: { job: Pick<Job, "stages" | "openings"> }) {
  const hired = job.stages.hired ?? 0;
  return (
    <span className="seats" title={`${hired} of ${job.openings} hired`}>
      <span aria-hidden className="seat-row">{Array.from({ length: Math.min(job.openings, SHOWN) }, (_, i) => (
        <span key={i} className="seat" data-taken={i < hired || undefined} style={{ "--i": i } as CSSProperties}>{i < hired && <Check />}</span>))}</span>
      <span>{hired} of {job.openings} hired</span>
    </span>
  );
}
