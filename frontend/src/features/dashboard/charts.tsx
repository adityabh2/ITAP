/**
 * The dashboard's own charts. One meaning per colour everywhere: blue is done or good, grey is neutral or still open,
 * amber needs a look. Every chart carries a legend and its figures are also available as CSV and to screen readers.
 */
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { ChartLegend, tooltipStyle } from "@/components/charts";
import { CHART_TOKENS, chartMotion } from "@/styles/tokens";

export const TONE = { good: CHART_TOKENS.c1, open: CHART_TOKENS.other, look: CHART_TOKENS.c2 } as const;
export type Series = { key: string; label: string; tone: keyof typeof TONE };

const tick = { fontSize: 11, fill: "var(--mut)" };

/** Bars per period, stacked by what happened. One series makes plain bars. */
export function PeriodBars<T extends { label: string }>({ data, series, label, unit = "", height = 240, max }: {
  data: T[]; series: Series[]; label: string; unit?: string; height?: number; max?: number;
}) {
  const say = (r: T) => `${r.label}: ${series.map((s) => `${s.label} ${(r as Record<string, unknown>)[s.key] ?? "none"}${unit}`).join(", ")}`;
  return (
    <div>
      {series.length > 1 && <ChartLegend className="mb-2" items={series.map((s) => ({ label: s.label, color: TONE[s.tone] }))} />}
      <div style={{ height }} role="img" aria-label={`${label}. ${data.map(say).join("; ")}`}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} margin={{ top: 8, right: 4, bottom: 0, left: -20 }} barCategoryGap="28%">
            <CartesianGrid vertical={false} stroke="var(--grid)" />
            <XAxis dataKey="label" tick={tick} axisLine={false} tickLine={false} minTickGap={12} />
            <YAxis allowDecimals={false} domain={max ? [0, max] : undefined} tick={tick} axisLine={false} tickLine={false} unit={unit} />
            <Tooltip {...tooltipStyle} formatter={(v: number, name: string) => [`${v}${unit}`, name]} />
            {series.map((s, i) => (
              <Bar key={s.key} dataKey={s.key} name={s.label} stackId="a" fill={TONE[s.tone]} stroke="var(--card-solid)" strokeWidth={series.length > 1 ? 1 : 0}
                radius={i === series.length - 1 ? [4, 4, 0, 0] : 0} maxBarSize={28} {...chartMotion()} />
            ))}
          </BarChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}

export type Part = { label: string; value: number; tone: keyof typeof TONE };

/** One bar split by share. The caller prints the numbers beside it. */
export function ShareBar({ parts, label }: { parts: Part[]; label: string }) {
  const shown = parts.filter((p) => p.value > 0);
  return (
    <div className="flex h-2.5 gap-[2px] overflow-hidden rounded" role="img" aria-label={`${label}: ${parts.map((p) => `${p.label} ${p.value}`).join(", ")}`}>
      {shown.map((p) => <span key={p.label} title={`${p.label}: ${p.value}`} style={{ flexGrow: p.value, flexBasis: 0, background: TONE[p.tone] }} />)}
    </div>
  );
}

/** Where the period's examinations stand: a split bar with every number written out. */
export function StatusSplit({ parts, label = "Examinations by status" }: { parts: Part[]; label?: string }) {
  const total = parts.reduce((n, p) => n + p.value, 0);
  return (
    <div>
      <ShareBar parts={parts} label={label} />
      <dl className="mt-4 divide-y divide-slate-100 text-sm">
        {parts.map((p) => (
          <div key={p.label} className="flex items-center gap-2.5 py-2.5">
            <i aria-hidden className="h-2.5 w-2.5 rounded-sm" style={{ background: TONE[p.tone] }} />
            <dt className="flex-1 text-slate-600">{p.label}</dt>
            <dd className="tabular-nums"><b className="font-semibold text-slate-900">{p.value}</b><span className="ml-2 inline-block w-10 text-right text-xs text-slate-500">{total ? Math.round((p.value / total) * 100) : 0}%</span></dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

export type SkillBand = { skill_id: number; skill: string; average: number | null; employees: number; strong: number; developing: number; needs_work: number };

/** For each skill: how many people are strong, developing or need work. */
export function SkillBands({ skills, limit = 8 }: { skills: SkillBand[]; limit?: number }) {
  return (
    <div>
      <ChartLegend className="mb-3" items={[{ label: "Strong (80% or more)", color: TONE.good }, { label: "Developing (50–79%)", color: TONE.open }, { label: "Needs work (below 50%)", color: TONE.look }]} />
      <ul className="space-y-3">
        {skills.slice(0, limit).map((s) => (
          <li key={s.skill_id} className="grid grid-cols-[minmax(0,9rem)_1fr_auto] items-center gap-3 text-[13px]">
            <span className="truncate text-slate-700" title={s.skill}>{s.skill}</span>
            <ShareBar label={s.skill} parts={[{ label: "Strong", value: s.strong, tone: "good" }, { label: "Developing", value: s.developing, tone: "open" }, { label: "Needs work", value: s.needs_work, tone: "look" }]} />
            <span className="w-[4.5rem] text-right text-xs text-slate-500">{s.employees} {s.employees === 1 ? "person" : "people"}</span>
          </li>
        ))}
      </ul>
      {skills.length > limit && <p className="mt-3 text-xs text-slate-500">The {limit} most tested of {skills.length} skills. The CSV holds all of them.</p>}
    </div>
  );
}
