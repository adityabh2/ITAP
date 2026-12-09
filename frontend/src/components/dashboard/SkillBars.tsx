import { ArrowDownRight, ArrowUpRight, Minus } from "lucide-react";

export type SkillBar = { id: number | string; name: string; percent: number | null; change?: number | null; hint?: string };

/** Horizontal percentage bars, one per skill, with the change since the first result. */
export function SkillBars({ items, onClick }: { items: SkillBar[]; onClick?: (s: SkillBar) => void }) {
  return (
    <ul className="space-y-3">
      {items.map((s) => {
        const p = Math.max(0, Math.min(100, s.percent ?? 0));
        const Row = onClick ? "button" : "div";
        return (
          <li key={s.id}>
            <Row type={onClick ? "button" : undefined} onClick={onClick ? () => onClick(s) : undefined}
              className="block w-full rounded-lg text-left focus-visible:outline-offset-2">
              <div className="mb-1 flex items-center gap-2 text-[13px]">
                <span className="min-w-0 flex-1 truncate font-medium text-slate-700">{s.name}</span>
                {s.change != null && (
                  <span className="inline-flex items-center gap-0.5 text-xs font-semibold tabular-nums"
                    style={{ color: s.change > 0 ? "var(--accent-teal)" : s.change < 0 ? "var(--accent-red)" : "var(--mut)" }}
                    aria-label={`Change ${s.change > 0 ? "+" : ""}${s.change} points`}>
                    {s.change > 0 ? <ArrowUpRight className="h-3 w-3" /> : s.change < 0 ? <ArrowDownRight className="h-3 w-3" /> : <Minus className="h-3 w-3" />}
                    {s.change > 0 ? "+" : ""}{s.change}
                  </span>
                )}
                <b className="w-11 text-right tabular-nums text-slate-900">{s.percent == null ? "—" : `${Math.round(s.percent)}%`}</b>
              </div>
              <div className="bar-track" role="presentation">
                <span className="bar-fill" data-tone={p < 40 ? "bad" : p < 60 ? "warn" : undefined} style={{ width: `${p}%` }} />
              </div>
              {s.hint && <div className="mt-0.5 text-[11px] text-slate-500">{s.hint}</div>}
            </Row>
          </li>
        );
      })}
    </ul>
  );
}
