/** The chosen skills, one line each: how well, how long, and a few words. Everything but the name is optional. */
import { useState } from "react";
import { MessageSquarePlus, X } from "lucide-react";
import { Input } from "@/components/ui";
import { cn } from "@/utils";
import { LEVELS, type Details, type Levels } from "./topics";

export function SkillRows({ selected, levels, onLevels, details, onDetails, onRemove }: {
  selected: string[]; levels: Levels; onLevels: (l: Levels) => void; onRemove: (n: string) => void; details?: Details; onDetails?: (d: Details) => void;
}) {
  const [open, setOpen] = useState<string[]>([]);
  return (
    <ul className="divide-y divide-slate-100 rounded-control border border-slate-200">
      {selected.map((n) => {
        const d = details?.[n];
        const set = (patch: Partial<NonNullable<typeof d>>) => onDetails?.({ ...details, [n]: { years: d?.years ?? null, note: d?.note ?? null, ...patch } });
        const noting = !!d?.note || open.includes(n);
        return (
          <li key={n.toLowerCase()} className="skill-row px-3 py-2">
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
              <span className="min-w-[7rem] flex-1 truncate text-sm font-medium text-slate-900">{n}</span>
              <span role="radiogroup" aria-label={`How well do you know ${n}?`} className="inline-flex rounded-control border border-slate-200 p-0.5">
                {LEVELS.map((l) => (
                  <button key={l.value} type="button" role="radio" aria-checked={levels[n] === l.value} onClick={() => onLevels({ ...levels, [n]: levels[n] === l.value ? null : l.value })}
                    className={cn("rounded px-2.5 py-1 text-xs font-medium transition-colors", levels[n] === l.value ? "bg-accent-600 text-white" : "text-slate-600 hover:bg-slate-100")}>{l.label}</button>
                ))}
              </span>
              {onDetails && <>
                <label className="flex items-center gap-1.5 text-xs text-slate-500">
                  <input type="number" min={0} max={60} step={0.5} inputMode="decimal" value={d?.years ?? ""} aria-label={`Years with ${n}`} placeholder="0"
                    onChange={(e) => set({ years: e.target.value === "" ? null : Math.max(0, Math.min(60, Number(e.target.value))) })} className="input h-8 w-16 px-2 text-center text-xs tabular-nums" /> years
                </label>
                {!noting && <button type="button" onClick={() => setOpen([...open, n])} aria-label={`Add a note about ${n}`} title="Add a note" className="grid h-7 w-7 place-items-center rounded-control text-slate-500 hover:bg-slate-100 hover:text-slate-900"><MessageSquarePlus aria-hidden className="h-4 w-4" /></button>}
              </>}
              <button type="button" onClick={() => onRemove(n)} aria-label={`Remove ${n}`} className="grid h-7 w-7 place-items-center rounded-control text-slate-500 hover:bg-slate-100 hover:text-slate-900"><X aria-hidden className="h-4 w-4" /></button>
            </div>
            {onDetails && noting && <Input className="mt-2 text-[13px]" maxLength={200} value={d?.note ?? ""} aria-label={`What you did with ${n}`} placeholder="What you did with it, in a few words" onChange={(e) => set({ note: e.target.value || null })} />}
          </li>
        );
      })}
    </ul>
  );
}
