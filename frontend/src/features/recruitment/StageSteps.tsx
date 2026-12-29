/** The hiring steps in one row, each with the number of people there. Pressing one shows only those people. */
import type { CSSProperties } from "react";
import { Check } from "lucide-react";
import { CountUp } from "@/components/ui";
import { PIPELINE, STAGE_LABELS, stepOf, type ApplicationDetail } from "./model";

export function StageSteps({ counts, stage, onChange }: { counts: Record<string, number>; stage: string; onChange: (stage: string) => void }) {
  const total = PIPELINE.reduce((n, p) => n + (counts[p.label] ?? 0), 0);
  const chosen = stage ? stepOf(stage.split(",")[0]) : -1;
  const steps = [{ label: "All", n: total, value: "" }, ...PIPELINE.map((p) => ({ label: p.label, n: counts[p.label] ?? 0, value: p.stages.join(",") }))];
  return (
    <div className="stage-row" role="group" aria-label="Candidates by step">
      {steps.map((s, i) => (
        <button key={s.label} type="button" aria-pressed={i - 1 === chosen} aria-label={`${s.label}, ${s.n}`} data-empty={!s.n || undefined} onClick={() => onChange(i - 1 === chosen ? "" : s.value)}>
          <span>{s.label}</span><b><CountUp value={s.n} /></b>
        </button>
      ))}
    </div>
  );
}

/** One person's way through the steps. Somebody who left keeps the mark of how far they came. */
export function Journey({ d }: { d: Pick<ApplicationDetail, "stage" | "history" | "candidate"> }) {
  const steps = PIPELINE.slice(0, -1), last = steps.length - 1;
  const now = stepOf(d.stage), left = now > last;
  const at = left ? Math.max(0, ...d.history.flatMap((h) => [h.from_stage, h.to_stage]).filter((s): s is string => !!s).map(stepOf).filter((i) => i <= last)) : now;
  return (
    <div className="track-wrap">
      <ol className="track journey" data-left={left || undefined} style={{ "--stops": steps.length, "--gone": at / last } as CSSProperties} aria-label={`${d.candidate}: ${left ? `${STAGE_LABELS[d.stage] ?? d.stage} after ${steps[at].label}` : steps[at].label}`}>
        {steps.map((s, i) => (
          <li key={s.label} data-passed={i <= at || undefined} data-here={(!left && i === at) || undefined} aria-current={!left && i === at ? "step" : undefined} style={{ "--i": i } as CSSProperties}>
            <span aria-hidden className="track-dot">{!left && i === at && <Check className="h-3.5 w-3.5" strokeWidth={3} />}</span>
            <span className="track-label">{s.label}</span>
          </li>
        ))}
      </ol>
    </div>
  );
}
