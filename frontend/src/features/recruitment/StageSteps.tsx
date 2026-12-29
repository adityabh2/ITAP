/** The hiring steps as solid blocks, each as tall as the number of people standing there. Pressing one shows only those people. */
import type { CSSProperties } from "react";
import { Check } from "lucide-react";
import { CountUp } from "@/components/ui";
import { useTilt } from "@/hooks/useTilt";
import { PIPELINE, STAGE_LABELS, stepOf, type ApplicationDetail } from "./model";

const TALLEST = 104;
const FACES = ["front", "back", "left", "right", "top"] as const;
/** A step's colour on the way from Applied to Hired; people who left are outside it. */
export const stepStyle = (i: number) => ({ "--i": i, "--way": `${Math.min(i, PIPELINE.length - 2) / (PIPELINE.length - 2) * 100}%` }) as CSSProperties;

export function StageSteps({ counts, stage, onChange }: { counts: Record<string, number>; stage: string; onChange: (stage: string) => void }) {
  const scene = useTilt<HTMLDivElement>(9);
  const most = Math.max(1, ...PIPELINE.map((p) => counts[p.label] ?? 0));
  const chosen = stage ? stepOf(stage.split(",")[0]) : -1;
  return (
    <div ref={scene} className="steps3d" role="group" aria-label="Candidates by step" data-filtered={chosen >= 0 || undefined}>
      {PIPELINE.map((p, i) => {
        const n = counts[p.label] ?? 0, on = i === chosen;
        return (
          <button key={p.label} type="button" className="step3d" aria-pressed={on} aria-label={`${p.label}, ${n}`} data-empty={!n || undefined} data-left={p.label === "Left" || undefined}
            style={{ ...stepStyle(i), "--h": `${n ? Math.max(10, Math.round((n / most) * TALLEST)) : 3}px` } as CSSProperties}
            onClick={() => onChange(on ? "" : p.stages.join(","))}>
            <b><CountUp value={n} /></b>
            <span aria-hidden className="block3d">{FACES.map((f) => <i key={f} data-face={f} />)}</span>
            <span className="step3d-label">{p.label}</span>
          </button>
        );
      })}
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
