/**
 * Where a person is in a step-by-step flow. Finished steps can be opened again; steps ahead open once they are reached.
 * With `complete` (one entry per step) every step can be opened, and the tick says whether it is filled in.
 */
import { Check } from "lucide-react";
import { cn } from "@/utils";

export function FlowSteps({ steps, current, reached = steps.length, complete, onStep }: { steps: readonly string[]; current: number; reached?: number; complete?: boolean[]; onStep: (i: number) => void }) {
  return (
    <nav aria-label="Progress" className="flow">
      <p className="mb-2 text-sm font-medium text-slate-700 md:hidden">Step {current + 1} of {steps.length}: {steps[current]}</p>
      <ol className="flex items-start">
        {steps.map((s, i) => {
          const done = (complete ? complete[i] : i < reached) && i !== current;
          return (
            <li key={s} className="relative flex-1">
              {i > 0 && <span aria-hidden className="flow-line"><span className="flow-fill" style={{ transform: `scaleX(${(complete ? i <= current || complete[i - 1] && complete[i] : i <= reached) ? 1 : 0})` }} /></span>}
              <button type="button" disabled={i > reached} onClick={() => onStep(i)} aria-current={i === current ? "step" : undefined} aria-label={`Step ${i + 1}: ${s}${done ? ", done" : ""}`}
                className="relative z-[1] flex w-full flex-col items-center gap-1.5 px-1 text-center disabled:cursor-not-allowed">
                <span className={cn("flow-dot", i === current ? "flow-now" : done && "flow-done")}>{done ? <Check aria-hidden className="h-4 w-4" /> : i + 1}</span>
                <span className={cn("hidden text-xs leading-tight md:block", i === current ? "font-semibold text-slate-900" : "text-slate-500")}>{s}</span>
              </button>
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
