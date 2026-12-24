import { Check } from "lucide-react";
import { useTilt } from "@/hooks/useTilt";

const OPTIONS = ["58%", "74%", "46%", "66%"];

/**
 * A small examination that plays on the sign-in panel: answers are picked, the time runs, the camera is on.
 * Decoration only (hidden from screen readers), without any figure, name or question that could pass for real data.
 */
export function ExamScene() {
  const ref = useTilt<HTMLDivElement>(8, "window");
  return (
    <div className="scene" aria-hidden ref={ref}>
     <div className="scene-world">
      <span className="scene-back" /><span className="scene-back" />
      <div className="scene-paper">
        <div className="flex items-center justify-between">
          <div className="space-y-2.5"><span className="scene-bar w-44" /><span className="scene-bar w-28 opacity-60" /></div>
          <svg className="scene-ring" viewBox="0 0 40 40"><circle cx="20" cy="20" r="15.9" /><circle cx="20" cy="20" r="15.9" pathLength={100} /></svg>
        </div>
        <div className="mt-4">
          {OPTIONS.map((w) => (
            <div key={w} className="scene-opt"><i /><span className="scene-bar" style={{ width: w }} /><span className="scene-pick"><Check strokeWidth={3} /></span></div>
          ))}
        </div>
        <div className="mt-5 flex gap-1.5 pr-24">{[0, 1, 2, 3, 4, 5].map((i) => <span key={i} className="scene-step" />)}</div>
      </div>
      <div className="scene-cam">
        <div className="scene-view">
          <svg viewBox="0 0 152 104">
            <path d="M34 104c2-24 18-34 42-34s40 10 42 34z" fill="#0f9d76" fillOpacity="0.55" />
            <circle cx="76" cy="44" r="19" fill="#c9d6ff" fillOpacity="0.85" />
            <path className="scene-face" d="M48 28v-8h9M95 20h9v8M104 62v8h-9M57 70h-9v-8" />
          </svg>
          <span className="scene-scan" />
        </div>
        <div className="mt-2 flex items-center justify-between px-1 text-[11px] font-medium text-indigo-100/80">
          <span className="flex items-center gap-1.5"><span className="scene-live" />Camera on</span>
          <span className="flex h-3 items-center gap-[3px]"><i className="scene-mic" /><i className="scene-mic" /><i className="scene-mic" /><i className="scene-mic" /></span>
        </div>
      </div>
     </div>
    </div>
  );
}
