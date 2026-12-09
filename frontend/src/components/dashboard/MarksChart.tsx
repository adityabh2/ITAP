import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { CHART_TOKENS, chartMotion } from "@/styles/tokens";
import { ChartLegend } from "@/components/charts";

export type MarkPoint = {
  attempt_id: number; assessment_id: number; assessment: string; at: string; score: number; max_score: number;
  percent: number; passed: boolean | null; pass_percent: number;
};

const tick = { fontSize: 11, fill: "var(--mut)" };
const dayLabel = (iso: string) => new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "short" });

function Tip({ active, payload }: { active?: boolean; payload?: { payload: MarkPoint & { label: string } }[] }) {
  if (!active || !payload?.length) return null;
  const p = payload[0].payload;
  return (
    <div className="min-w-[180px] rounded-lg border px-3 py-2 text-xs shadow-raised" style={{ background: "var(--raised)", borderColor: "var(--line)", color: "var(--ink)" }}>
      <div className="font-semibold">{p.assessment}</div>
      <div className="mb-1.5 text-[11px]" style={{ color: "var(--mut)" }}>{new Date(p.at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" })}</div>
      <div className="flex justify-between gap-4"><span style={{ color: "var(--mut)" }}>Marks</span><b className="tabular-nums">{p.score} / {p.max_score}</b></div>
      <div className="flex justify-between gap-4"><span style={{ color: "var(--mut)" }}>Percentage</span><b className="tabular-nums">{p.percent}%</b></div>
      <div className="flex justify-between gap-4"><span style={{ color: "var(--mut)" }}>Pass mark</span><b className="tabular-nums">{p.pass_percent}%</b></div>
      {p.passed != null && <div className="mt-1 font-semibold" style={{ color: p.passed ? "var(--accent-teal)" : "var(--accent-red)" }}>{p.passed ? "Passed" : "Not passed"}</div>}
    </div>
  );
}

/** Marks over time: one point per result, the pass mark of each result as a dashed stepped line, and the average
 *  as a dashed reference line. Clicking a point opens that result. */
export function MarksChart({ points, average, onPointClick, height = 260 }: {
  points: MarkPoint[]; average?: number | null; onPointClick?: (p: MarkPoint) => void; height?: number;
}) {
  const data = points.map((p, i) => ({ ...p, label: `${dayLabel(p.at)}${points.filter((q) => dayLabel(q.at) === dayLabel(p.at)).length > 1 ? ` #${i + 1}` : ""}` }));
  return (
    <div>
      <ResponsiveContainer width="100%" height={height}>
        <LineChart data={data} margin={{ top: 8, right: 12, left: -16, bottom: 0 }}>
          <CartesianGrid stroke={CHART_TOKENS.grid} vertical={false} />
          <XAxis dataKey="label" tick={tick} tickLine={false} axisLine={false} minTickGap={16} />
          <YAxis domain={[0, 100]} tick={tick} tickLine={false} axisLine={false} unit="%" width={48} />
          <Tooltip content={<Tip />} cursor={{ stroke: "var(--line)" }} wrapperStyle={{ outline: "none", zIndex: 20 }} />
          {average != null && <ReferenceLine y={average} stroke="var(--accent-violet)" strokeDasharray="2 4" strokeWidth={1.5} ifOverflow="extendDomain" />}
          <Line type="stepAfter" dataKey="pass_percent" stroke="var(--accent-amber)" strokeDasharray="6 4" strokeWidth={1.5} dot={false} activeDot={false} {...chartMotion()} />
          <Line type="monotone" dataKey="percent" stroke="var(--accent-indigo)" strokeWidth={2.5} {...chartMotion()}
            dot={{ r: 4, strokeWidth: 2, fill: "var(--card-solid)", cursor: onPointClick ? "pointer" : undefined }}
            activeDot={{ r: 6, cursor: onPointClick ? "pointer" : undefined,
              onClick: (_: unknown, e: any) => { const p = e?.payload as MarkPoint | undefined; if (p && onPointClick) onPointClick(p); } }} />
        </LineChart>
      </ResponsiveContainer>
      <ChartLegend className="mt-2 justify-center" items={[
        { label: "Your marks (%)", color: "var(--accent-indigo)" },
        { label: "Pass mark", color: "var(--accent-amber)" },
        ...(average != null ? [{ label: `Average ${average}%`, color: "var(--accent-violet)" }] : []),
      ]} />
    </div>
  );
}
