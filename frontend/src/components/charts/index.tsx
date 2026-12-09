/**
 * Animated charts. One categorical palette in fixed order (CSS vars --c1..--c4, validated for
 * colour-blind separation in light and dark); more than four slices fold into "Other".
 * Every chart has a hover tooltip (ChartTooltip), recessive grid/axes and a text label so colour is never alone.
 * Motion (draw-in, grow, count-up) switches off under prefers-reduced-motion.
 */
import { useId, useMemo, useRef, useState, type ReactNode } from "react";
import {
  Area, AreaChart, Bar, BarChart, CartesianGrid, Legend, PolarAngleAxis, PolarGrid, PolarRadiusAxis, Radar, RadarChart,
  ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { cn } from "@/utils";
import { CountUp } from "@/components/ui";
import { CHART_TOKENS, SERIES, chartMotion } from "@/styles/tokens";

export const PALETTE: string[] = [...SERIES];
const OTHER = CHART_TOKENS.other;

/** Curated hues: main stroke, a deeper end for gradients, a light start and a soft tint for backgrounds. */
export const HUE = {
  indigo: { c: "#3157e0", d: "#2447c4", l: "#c3d0f8", soft: "rgba(49,87,224,.12)" },
  emerald: { c: "#7c5cf0", d: "#5b3fe0", l: "#5eead4", soft: "rgba(124,92,240,.12)" },
  sky: { c: "#0ea5e9", d: "#0369a1", l: "#7dd3fc", soft: "rgba(14,165,233,.12)" },
  violet: { c: "#7c5cf0", d: "#5b3fe0", l: "#5eead4", soft: "rgba(124,92,240,.12)" },
  amber: { c: "#f59e0b", d: "#c2410c", l: "#fcd34d", soft: "rgba(245,158,11,.14)" },
  rose: { c: "#f43f5e", d: "#be123c", l: "#fda4af", soft: "rgba(244,63,94,.12)" },
} as const;
export type HueName = keyof typeof HUE;

const tick = { fontSize: 11, fill: "var(--mut)" };

// ---------------------------------------------------------------- Tooltip

type TipItem = { name?: any; value?: any; color?: string; stroke?: string; fill?: string; dataKey?: any; payload?: any; unit?: string };

const solid = (c?: string) => (c && !c.startsWith("url(") ? c : undefined);
const fmtNum = (v: unknown) => (typeof v === "number" ? v.toLocaleString(undefined, { maximumFractionDigits: 2 }) : String(v ?? "—"));

/**
 * The one chart tooltip: a raised card with the category on top and one row per series (coloured dot, name, value).
 * Honours Recharts' `formatter` / `labelFormatter` props, so `<Tooltip {...tooltipStyle} formatter={...} />` keeps working.
 * `colors` maps a dataKey or series name to its dot colour where the series is painted with a gradient.
 */
export function ChartTooltip(props: {
  active?: boolean; payload?: TipItem[]; label?: any;
  formatter?: (value: any, name: any, item: any, index: number, payload: any) => any;
  labelFormatter?: (label: any, payload: any[]) => ReactNode;
  colors?: Record<string, string>; hideLabel?: boolean;
}) {
  const { active, payload, label, formatter, labelFormatter, colors, hideLabel } = props;
  if (!active || !payload?.length) return null;
  const head = labelFormatter ? labelFormatter(label, payload) : label;
  return (
    <div className="min-w-[148px] max-w-[260px] rounded-lg border px-3 py-2 text-xs shadow-raised"
      style={{ background: "var(--raised)", borderColor: "var(--line)", color: "var(--ink)" }}>
      {!hideLabel && head != null && head !== "" && <div className="mb-1.5 font-semibold" style={{ color: "var(--ink)" }}>{head}</div>}
      <ul className="space-y-1">
        {payload.map((it, i) => {
          let value: ReactNode = `${fmtNum(it.value)}${it.unit ?? ""}`;
          let name: ReactNode = it.name;
          if (formatter) {
            const r = formatter(it.value, it.name, it, i, payload);
            if (Array.isArray(r)) { value = r[0]; name = r[1] ?? name; } else if (r != null) value = r;
          }
          const key = String(it.dataKey ?? it.name ?? i);
          const dot = colors?.[key] ?? colors?.[String(it.name)] ?? solid(it.color) ?? solid(it.stroke) ?? solid(it.payload?.fill) ?? CHART_TOKENS.c1;
          return (
            <li key={key + i} className="flex items-center gap-2">
              <span aria-hidden className="h-2 w-2 shrink-0 rounded-full" style={{ background: dot }} />
              <span className="min-w-0 flex-1 truncate" style={{ color: "var(--mut)" }}>{name}</span>
              <span className="pl-3 font-semibold tabular-nums">{value}</span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

/** Spread onto any Recharts <Tooltip>: the shared tooltip card, a quiet cursor and a short fade. */
export const tooltipStyle = {
  content: <ChartTooltip />,
  // Kept for callers that read them; the custom content above draws the card.
  contentStyle: {
    fontSize: 12, borderRadius: 12, border: "1px solid var(--line)", background: "var(--card-solid)", color: "var(--ink)",
    boxShadow: "var(--shadow-raised)",
  },
  labelStyle: { color: "var(--mut)", fontWeight: 600, marginBottom: 2 },
  itemStyle: { color: "var(--ink)" },
  cursor: { fill: CHART_TOKENS.cursor },
  wrapperStyle: { outline: "none", zIndex: 20 },
  animationDuration: 150,
};

/** Fold anything past four series into "Other" so hues are never cycled. */
function fold<T extends { label: string; value: number }>(data: T[]) {
  if (data.length <= 4) return data.map((d, i) => ({ ...d, color: PALETTE[i] }));
  const head = data.slice(0, 3).map((d, i) => ({ ...d, color: PALETTE[i] }));
  const rest = data.slice(3).reduce((s, d) => s + d.value, 0);
  return [...head, { label: "Other", value: rest, color: OTHER } as T & { color: string }];
}

/** Small legend row: coloured dot plus label. */
export function ChartLegend({ items, className }: { items: { label: ReactNode; color: string }[]; className?: string }) {
  return (
    <div className={cn("flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-slate-500", className)}>
      {items.map((it, i) => <span key={i} className="inline-flex items-center gap-1.5"><span aria-hidden className="h-2 w-2 rounded-full" style={{ background: it.color }} />{it.label}</span>)}
    </div>
  );
}

// ---------------------------------------------------------------- Donut

export function Donut({ data, centerLabel, size = 150, format = (v: number) => String(v) }: {
  data: { label: string; value: number }[]; centerLabel?: string; size?: number; format?: (v: number) => string;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const rows = fold(data.filter((d) => d.value > 0));
  const total = rows.reduce((s, d) => s + d.value, 0);
  const r = 54, C = 2 * Math.PI * r;
  let off = 0;
  if (!total) return <p className="py-6 text-center text-sm text-slate-500">No data yet</p>;
  const active = hover != null ? rows[hover] : null;
  return (
    <div className="flex flex-wrap items-center justify-center gap-6">
      <svg viewBox="0 0 140 140" width={size} height={size} role="img"
        aria-label={rows.map((d) => `${d.label} ${d.value}`).join(", ")} className="shrink-0 overflow-visible">
        <circle cx="70" cy="70" r={r} fill="none" stroke="var(--line)" strokeWidth="18" />
        {rows.map((d, i) => {
          const len = (d.value / total) * C;
          const seg = (
            <circle key={d.label} cx="70" cy="70" r={r} fill="none" stroke={d.color} strokeWidth={hover === i ? 22 : 18}
              strokeDasharray={`${Math.max(0, len - (rows.length > 1 ? 2 : 0))} ${C}`} strokeDashoffset={-off}
              transform="rotate(-90 70 70)" className="cursor-pointer transition-[stroke-width] duration-200"
              style={{ animation: `donut-in 1s cubic-bezier(.16,1,.3,1) ${i * 0.12 + 0.15}s both`, ["--C" as any]: C }}
              onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
              <title>{`${d.label}: ${format(d.value)} (${Math.round((d.value / total) * 100)}%)`}</title>
            </circle>
          );
          off += len;
          return seg;
        })}
        <text x="70" y={centerLabel ? 70 : 76} textAnchor="middle" fontSize="22" fontWeight="800" fill="var(--ink)" fontFamily="'Plus Jakarta Sans Variable', sans-serif">
          {active ? format(active.value) : format(total)}
        </text>
        {centerLabel && (
          <text x="70" y="88" textAnchor="middle" fontSize="10.5" fill="var(--mut)">{active ? active.label : centerLabel}</text>
        )}
        <style>{`@keyframes donut-in{from{stroke-dasharray:0 var(--C)}}`}</style>
      </svg>
      <ul className="min-w-[150px] space-y-1.5 text-[13px]">
        {rows.map((d, i) => (
          <li key={d.label} className={cn("flex items-center gap-2 rounded-md px-1 transition-colors", hover === i && "bg-accent-50/60")}
            onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
            <i className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: d.color }} />
            <span className="text-slate-700">{d.label}</span>
            <b className="ml-auto pl-4 tabular-nums text-slate-900">{format(d.value)}</b>
            <span className="w-9 text-right text-xs tabular-nums text-slate-500">{Math.round((d.value / total) * 100)}%</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

// ---------------------------------------------------------------- Gauge

export function Gauge({ value, label, size = 120, tone = "accent" }: { value: number | null | undefined; label: string; size?: number; tone?: "accent" | "good" | "warn" | "bad" }) {
  const v = Math.max(0, Math.min(100, value ?? 0));
  const r = 44, C = 2 * Math.PI * r;
  const stroke = { accent: CHART_TOKENS.c1, good: CHART_TOKENS.good, warn: CHART_TOKENS.warn, bad: CHART_TOKENS.bad }[tone];
  return (
    <div className="flex flex-col items-center">
      <svg viewBox="0 0 110 110" width={size} height={size} role="img" aria-label={`${label}: ${value == null ? "no data" : `${v}%`}`}>
        <circle cx="55" cy="55" r={r} fill="none" stroke="var(--line)" strokeWidth="10" />
        {value != null && (
          <circle cx="55" cy="55" r={r} fill="none" stroke={stroke} strokeWidth="10" strokeLinecap="round"
            strokeDasharray={`${(v / 100) * C} ${C}`} transform="rotate(-90 55 55)"
            style={{ animation: "gauge-in 1.2s cubic-bezier(.16,1,.3,1) .15s both", ["--C" as any]: C }} />
        )}
        <text x="55" y="60" textAnchor="middle" fontSize="20" fontWeight="800" fill="var(--ink)" fontFamily="'Plus Jakarta Sans Variable', sans-serif">
          {value == null ? "—" : `${Math.round(v)}%`}
        </text>
        <style>{`@keyframes gauge-in{from{stroke-dasharray:0 var(--C)}}`}</style>
      </svg>
      <div className="mt-1 text-center text-xs font-medium text-slate-500">{label}</div>
    </div>
  );
}

// ---------------------------------------------------------------- Horizontal bar list

export function BarList({ items, format = (v: number) => String(v), max }: {
  items: { label: ReactNode; value: number; hint?: ReactNode; tone?: "accent" | "warn" | "bad" | "good" }[]; format?: (v: number) => string; max?: number;
}) {
  const top = max ?? Math.max(1, ...items.map((i) => i.value));
  const tones = {
    accent: "linear-gradient(90deg, #7c98f0, #3157e0)", warn: "linear-gradient(90deg, #fbbf24, #f59e0b)",
    bad: "linear-gradient(90deg, #fb7185, #f43f5e)", good: "linear-gradient(90deg, #34d399, #10b981)",
  };
  return (
    <ul className="space-y-3">
      {items.map((it, i) => (
        <li key={i} className="text-[13px]">
          <div className="mb-1 flex items-center justify-between gap-3">
            <span className="truncate text-slate-700">{it.label}</span>
            <span className="shrink-0 font-semibold tabular-nums text-slate-900">{format(it.value)}{it.hint && <span className="ml-1 font-normal text-slate-500">{it.hint}</span>}</span>
          </div>
          <div className="h-2 overflow-hidden rounded-full bg-slate-100">
            <div className="h-full origin-left animate-grow-x rounded-full"
              style={{ width: `${Math.max(2, (it.value / top) * 100)}%`, background: tones[it.tone ?? "accent"], animationDelay: `${i * 70 + 150}ms` }} />
          </div>
        </li>
      ))}
    </ul>
  );
}

// ---------------------------------------------------------------- Area trend (single series)

export function TrendArea({ data, x, y, label, unit = "", domain, height = 220, format }: {
  data: any[]; x: string; y: string; label: string; unit?: string; domain?: [number, number]; height?: number; format?: (v: number) => string;
}) {
  const gid = useId().replace(/:/g, "");
  return (
    <div style={{ height }} role="img" aria-label={label}>
      <ResponsiveContainer width="100%" height="100%">
        <AreaChart data={data} margin={{ top: 10, right: 12, bottom: 0, left: -14 }}>
          <defs>
            <linearGradient id={gid} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor={CHART_TOKENS.c1} stopOpacity={0.3} />
              <stop offset="100%" stopColor={CHART_TOKENS.c1} stopOpacity={0} />
            </linearGradient>
          </defs>
          <CartesianGrid vertical={false} strokeDasharray="3 4" stroke="var(--grid)" />
          <XAxis dataKey={x} tick={tick} axisLine={false} tickLine={false} />
          <YAxis domain={domain} tick={tick} axisLine={false} tickLine={false} unit={unit} />
          <Tooltip {...tooltipStyle} cursor={{ stroke: CHART_TOKENS.c1, strokeDasharray: "4 4", strokeOpacity: 0.5 }}
            formatter={(v: number) => [format ? format(v) : `${fmtNum(v)}${unit}`, label]} />
          <Area type="monotone" dataKey={y} name={label} stroke={CHART_TOKENS.c1} strokeWidth={2.5} fill={`url(#${gid})`}
            dot={data.length > 12 ? false : { r: 3.5, fill: "var(--card-solid)", stroke: CHART_TOKENS.c1, strokeWidth: 2 }}
            activeDot={{ r: 5, strokeWidth: 2, stroke: "var(--card-solid)" }} animationDuration={1100} {...chartMotion()} />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}

// ---------------------------------------------------------------- Bars (single series, gradient)

export function GradientBars({ data, x, y, label, unit = "", height = 240, horizontal = false, domain, format }: {
  data: any[]; x: string; y: string; label: string; unit?: string; height?: number; horizontal?: boolean; domain?: [number, number]; format?: (v: number, row: any) => string;
}) {
  const fmt = (v: number, _n: any, item: any) => [format ? format(v, item?.payload) : `${fmtNum(v)}${unit}`, label];
  const gid = useId().replace(/:/g, "");
  const grad = (
    <defs>
      <linearGradient id={`gb${gid}`} x1={horizontal ? "1" : "0"} y1="0" x2="0" y2={horizontal ? "0" : "1"}>
        <stop offset="0%" stopColor="var(--c1)" stopOpacity={1} />
        <stop offset="100%" stopColor="var(--c1)" stopOpacity={0.55} />
      </linearGradient>
    </defs>
  );
  return (
    <div style={{ height }} role="img" aria-label={label}>
      <ResponsiveContainer width="100%" height="100%">
        {horizontal ? (
          <BarChart data={data} layout="vertical" margin={{ top: 4, right: 16, bottom: 4, left: 8 }}>
            {grad}
            <CartesianGrid horizontal={false} strokeDasharray="3 4" stroke="var(--grid)" />
            <XAxis type="number" allowDecimals={false} domain={domain} tick={tick} axisLine={false} tickLine={false} unit={unit} />
            <YAxis type="category" dataKey={x} width={130} tick={{ ...tick, fill: "var(--ink)" }} axisLine={false} tickLine={false} />
            <Tooltip {...tooltipStyle} content={<ChartTooltip colors={{ [y]: HUE.indigo.c }} />} formatter={fmt as any} />
            <Bar dataKey={y} name={label} fill={`url(#gb${gid})`} radius={[0, 6, 6, 0]} maxBarSize={18} animationDuration={1000} {...chartMotion()} />
          </BarChart>
        ) : (
          <BarChart data={data} margin={{ top: 8, right: 8, bottom: 4, left: -16 }}>
            {grad}
            <CartesianGrid vertical={false} strokeDasharray="3 4" stroke="var(--grid)" />
            <XAxis dataKey={x} tick={tick} axisLine={false} tickLine={false} interval={0} />
            <YAxis allowDecimals={false} domain={domain} tick={tick} axisLine={false} tickLine={false} unit={unit} />
            <Tooltip {...tooltipStyle} content={<ChartTooltip colors={{ [y]: HUE.indigo.c }} />} formatter={fmt as any} />
            <Bar dataKey={y} name={label} fill={`url(#gb${gid})`} radius={[6, 6, 2, 2]} maxBarSize={40} animationDuration={1000} {...chartMotion()} />
          </BarChart>
        )}
      </ResponsiveContainer>
    </div>
  );
}

// ---------------------------------------------------------------- Skill radar (actual vs required)

export function SkillRadar({ data, height = 280 }: { data: { skill: string; actual: number; required: number }[]; height?: number }) {
  if (data.length < 3) return null;
  return (
    <div style={{ height }} role="img" aria-label="Skill levels: actual versus required">
      <ResponsiveContainer width="100%" height="100%">
        <RadarChart data={data} outerRadius="72%">
          <PolarGrid stroke="var(--grid)" />
          <PolarAngleAxis dataKey="skill" tick={{ fontSize: 11, fill: "var(--ink)" }} />
          <PolarRadiusAxis domain={[0, 5]} tickCount={6} tick={{ fontSize: 9, fill: "var(--mut)" }} axisLine={false} angle={90} />
          <Radar name="Required" dataKey="required" stroke="var(--c2)" strokeWidth={2} strokeDasharray="5 4" fill="none" animationDuration={900} {...chartMotion()} />
          <Radar name="Current level" dataKey="actual" stroke="var(--c1)" strokeWidth={2} fill="var(--c1)" fillOpacity={0.25} animationDuration={1200} {...chartMotion()} />
          <Tooltip {...tooltipStyle} />
          <Legend iconType="circle" wrapperStyle={{ fontSize: 12, color: "var(--ink)" }} />
        </RadarChart>
      </ResponsiveContainer>
    </div>
  );
}

// ---------------------------------------------------------------- Stacked progress strip

export function SegmentStrip({ segments, label }: { segments: { label: string; value: number }[]; label: string }) {
  const rows = fold(segments.filter((s) => s.value > 0));
  const total = rows.reduce((s, d) => s + d.value, 0);
  if (!total) return null;
  return (
    <div>
      <div className="flex h-3 gap-[2px] overflow-hidden rounded-full" role="img" aria-label={`${label}: ${rows.map((r) => `${r.label} ${r.value}`).join(", ")}`}>
        {rows.map((r, i) => (
          <div key={r.label} title={`${r.label}: ${r.value}`} className="h-full origin-left animate-grow-x first:rounded-l-full last:rounded-r-full"
            style={{ width: `${(r.value / total) * 100}%`, background: r.color, animationDelay: `${i * 90}ms` }} />
        ))}
      </div>
      <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-slate-600">
        {rows.map((r) => (
          <span key={r.label} className="inline-flex items-center gap-1.5">
            <i className="h-2 w-2 rounded-full" style={{ background: r.color }} />{r.label} <b className="tabular-nums text-slate-900">{r.value}</b>
          </span>
        ))}
      </div>
    </div>
  );
}

/** Big headline number for hero tiles. */
export function HeroNumber({ value, suffix, label }: { value: number | null | undefined; suffix?: string; label: string }) {
  return (
    <div>
      <div className="font-display text-4xl font-extrabold tracking-tight text-slate-900 tabular-nums">
        {value == null ? "—" : <CountUp value={value} decimals={Number.isInteger(value) ? 0 : 1} suffix={suffix} />}
      </div>
      <div className="text-xs font-medium text-slate-500">{label}</div>
    </div>
  );
}

// ---------------------------------------------------------------- Sparkline

/** Tiny trend line (pure SVG) with an optional soft area; draws in from the left. */
export function Sparkline({ data, color = HUE.indigo.c, height = 40, area = true, strokeWidth = 2, className, label }: {
  data: (number | null | undefined)[]; color?: string; height?: number; area?: boolean; strokeWidth?: number; className?: string; label?: string;
}) {
  const id = useId().replace(/:/g, "");
  const vals = data.map((v) => (typeof v === "number" && Number.isFinite(v) ? v : 0));
  if (vals.length < 2) return <div className={className} style={{ height }} aria-hidden />;
  const W = 100, pad = strokeWidth + 1;
  const min = Math.min(...vals), max = Math.max(...vals), span = max - min || 1;
  const pts = vals.map((v, i) => [(i / (vals.length - 1)) * W, pad + (1 - (v - min) / span) * (height - pad * 2)] as const);
  // Smooth curve that never overshoots: horizontal tangents at every point.
  let d = `M${pts[0][0]},${pts[0][1]}`;
  for (let i = 1; i < pts.length; i++) {
    const [x0, y0] = pts[i - 1], [x1, y1] = pts[i], mx = (x0 + x1) / 2;
    d += ` C${mx},${y0} ${mx},${y1} ${x1},${y1}`;
  }
  return (
    <svg viewBox={`0 0 ${W} ${height}`} preserveAspectRatio="none" width="100%" height={height} className={cn("block overflow-visible", className)}
      role={label ? "img" : undefined} aria-label={label} aria-hidden={label ? undefined : true}>
      <defs>
        <linearGradient id={`sf${id}`} x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor={color} stopOpacity={0.28} /><stop offset="1" stopColor={color} stopOpacity={0} /></linearGradient>
        <clipPath id={`sc${id}`}><rect x="0" y="-10" width={W} height={height + 20} className="origin-left animate-grow-x" style={{ animationDuration: "1.1s" }} /></clipPath>
      </defs>
      <g clipPath={`url(#sc${id})`}>
        {area && <path d={`${d} L${W},${height} L0,${height} Z`} fill={`url(#sf${id})`} />}
        <path d={d} fill="none" stroke={color} strokeWidth={strokeWidth} strokeLinecap="round" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
      </g>
    </svg>
  );
}

// ---------------------------------------------------------------- Radial progress

/** Animated ring with the figure in the centre (pass rate, participation, a personal score). */
export function RadialProgress({ value, max = 100, label, sublabel, size = 148, thickness = 12, hue = "indigo", suffix = "%", decimals = 0 }: {
  value: number | null | undefined; max?: number; label?: ReactNode; sublabel?: ReactNode; size?: number; thickness?: number;
  hue?: HueName; suffix?: string; decimals?: number;
}) {
  const gid = useId().replace(/:/g, "");
  const h = HUE[hue];
  const r = 50 - thickness / 2 - 1, C = 2 * Math.PI * r;
  const frac = value == null ? 0 : Math.max(0, Math.min(1, value / max));
  const text = typeof label === "string" ? label : "Progress";
  return (
    <div className="relative grid shrink-0 place-items-center" style={{ width: size, height: size }}
      role="img" aria-label={`${text}: ${value == null ? "no data" : `${Math.round(value * 10 ** decimals) / 10 ** decimals}${suffix}`}`}>
      <svg viewBox="0 0 100 100" className="absolute inset-0 h-full w-full -rotate-90" aria-hidden>
        <defs>
          <linearGradient id={`rp${gid}`} x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor={h.l} /><stop offset="1" stopColor={h.d} /></linearGradient>
        </defs>
        <circle cx="50" cy="50" r={r} fill="none" stroke="var(--line)" strokeWidth={thickness} />
        {value != null && frac > 0 && (
          <circle cx="50" cy="50" r={r} fill="none" stroke={`url(#rp${gid})`} strokeWidth={thickness} strokeLinecap="round"
            strokeDasharray={`${frac * C} ${C}`}
            style={{ animation: "donut-in 1.2s cubic-bezier(.16,1,.3,1) .15s both", ["--C" as any]: C, transition: "stroke-dasharray .6s cubic-bezier(.16,1,.3,1)" }} />
        )}
      </svg>
      <div className="relative text-center leading-none">
        <div className="figure font-semibold text-slate-900" style={{ fontSize: Math.round(size * 0.19) }}>
          {value == null ? "—" : <CountUp value={value} decimals={decimals} suffix={suffix} />}
        </div>
        {label && <div className="mt-1.5 text-[11px] font-medium text-slate-500">{label}</div>}
        {sublabel && <div className="mt-0.5 text-[10.5px] text-slate-400">{sublabel}</div>}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- Horizontal bars (ranked)

/** Ranked horizontal bars with readable labels above each bar and the value on the right. */
export function HorizontalBars({ items, format = (v: number) => fmtNum(v), max, hue = "indigo", ranked = true, sort = true, limit, empty = "No data yet" }: {
  items: { label: string; value: number; hint?: ReactNode }[]; format?: (v: number) => string; max?: number; hue?: HueName;
  ranked?: boolean; sort?: boolean; limit?: number; empty?: ReactNode;
}) {
  const rows = useMemo(() => {
    const r = sort ? [...items].sort((a, b) => b.value - a.value) : items;
    return limit ? r.slice(0, limit) : r;
  }, [items, sort, limit]);
  if (!rows.length) return <p className="py-6 text-center text-sm text-slate-500">{empty}</p>;
  const top = max ?? Math.max(1, ...rows.map((i) => i.value));
  const h = HUE[hue];
  return (
    <ol className="space-y-3.5">
      {rows.map((it, i) => (
        <li key={`${it.label}-${i}`} className="group grid grid-cols-[auto_1fr_auto] items-center gap-x-3 gap-y-1 text-[13px]">
          {ranked ? <span className="medal row-span-2 self-center" data-rank={i + 1}>{i + 1}</span> : <span />}
          <span className="truncate text-slate-700 transition-colors group-hover:text-slate-900" title={it.label}>{it.label}</span>
          <span className="text-right font-semibold tabular-nums text-slate-900">
            {format(it.value)}{it.hint && <span className="ml-1.5 text-xs font-normal text-slate-500">{it.hint}</span>}
          </span>
          <div className="bar-track col-span-2 col-start-2">
            <span className="bar-fill transition-[filter] duration-fast group-hover:brightness-110" data-tone={max === 100 && hue === "indigo" ? (it.value < 40 ? "bad" : it.value < 60 ? "warn" : undefined) : undefined}
              style={{ width: `${Math.max(2, (it.value / top) * 100)}%`, animationDelay: `${i * 60 + 120}ms`, ...(hue === "indigo" ? {} : { background: `linear-gradient(90deg, ${h.d}, ${h.c} 60%, ${h.l})` }) }} />
          </div>
        </li>
      ))}
    </ol>
  );
}

// ---------------------------------------------------------------- Distribution (histogram)

/** Histogram with gradient bars and an optional dashed marker (e.g. the average) on one category. */
export function DistributionBars({ data, x, y, label, height = 240, hue = "indigo", marker, format }: {
  data: any[]; x: string; y: string; label: string; height?: number; hue?: HueName;
  /** Category value to mark, with its caption (e.g. { x: "70–79", label: "Average 74%" }). */
  marker?: { x: string; label: string } | null;
  format?: (v: number) => string;
}) {
  const gid = useId().replace(/:/g, "");
  const h = HUE[hue];
  return (
    <div style={{ height }} role="img" aria-label={`${label}: ${data.map((d) => `${d[x]} ${d[y]}`).join(", ")}`}>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: marker ? 22 : 8, right: 8, bottom: 0, left: -18 }} barCategoryGap="14%">
          <defs>
            <linearGradient id={`db${gid}`} x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor={h.c} /><stop offset="1" stopColor={h.d} stopOpacity={0.75} /></linearGradient>
          </defs>
          <CartesianGrid vertical={false} strokeDasharray="3 4" stroke="var(--grid)" />
          <XAxis dataKey={x} tick={{ ...tick, fontSize: 10.5 }} axisLine={false} tickLine={false} interval={0} />
          <YAxis allowDecimals={false} tick={tick} axisLine={false} tickLine={false} />
          <Tooltip {...tooltipStyle} content={<ChartTooltip colors={{ [y]: h.c }} />}
            formatter={(v: number) => [format ? format(v) : fmtNum(v), label]} />
          <Bar dataKey={y} name={label} fill={`url(#db${gid})`} radius={[5, 5, 1, 1]} maxBarSize={44} animationDuration={900} {...chartMotion()} />
          {marker && (
            <ReferenceLine x={marker.x} stroke="var(--ink)" strokeOpacity={0.55} strokeDasharray="4 3" ifOverflow="extendDomain"
              label={{ value: marker.label, position: "top", fill: "var(--ink)", fontSize: 11, fontWeight: 600 }} />
          )}
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

// ---------------------------------------------------------------- Stacked / multi-series area

/** Several series as areas (stacked by default) with a legend and the shared tooltip. */
export function StackedArea({ data, x, series, height = 240, stacked = true, unit = "", format, xInterval, legend = true }: {
  data: any[]; x: string; series: { key: string; label: string; hue?: HueName }[]; height?: number; stacked?: boolean; unit?: string;
  format?: (v: number) => string; xInterval?: number | "preserveStartEnd"; legend?: boolean;
}) {
  const gid = useId().replace(/:/g, "");
  const order: HueName[] = ["indigo", "emerald", "sky", "violet", "amber", "rose"];
  const ss = series.map((s, i) => ({ ...s, h: HUE[s.hue ?? order[i % order.length]] }));
  const colors = Object.fromEntries(ss.map((s) => [s.key, s.h.c]));
  return (
    <div>
      {legend && <ChartLegend className="mb-3" items={ss.map((s) => ({ label: s.label, color: s.h.c }))} />}
      <div style={{ height }} role="img" aria-label={series.map((s) => s.label).join(" and ") + " over time"}>
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={data} margin={{ top: 6, right: 8, bottom: 0, left: -18 }}>
            <defs>
              {ss.map((s) => (
                <linearGradient key={s.key} id={`sa${gid}${s.key}`} x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0" stopColor={s.h.c} stopOpacity={0.3} /><stop offset="1" stopColor={s.h.c} stopOpacity={0.02} />
                </linearGradient>
              ))}
            </defs>
            <CartesianGrid vertical={false} strokeDasharray="3 4" stroke="var(--grid)" />
            <XAxis dataKey={x} tick={tick} axisLine={false} tickLine={false} interval={xInterval ?? "preserveStartEnd"} minTickGap={16} />
            <YAxis allowDecimals={false} tick={tick} axisLine={false} tickLine={false} unit={unit} />
            <Tooltip {...tooltipStyle} content={<ChartTooltip colors={colors} />} cursor={{ stroke: "var(--mut)", strokeDasharray: "4 4", strokeOpacity: 0.4 }}
              formatter={(v: number, name: string) => [format ? format(v) : `${fmtNum(v)}${unit}`, name]} />
            {ss.map((s, i) => (
              <Area key={s.key} type="monotone" dataKey={s.key} name={s.label} stackId={stacked ? "1" : undefined} stroke={s.h.c} strokeWidth={2}
                fill={`url(#sa${gid}${s.key})`} activeDot={{ r: 4, strokeWidth: 2, stroke: "var(--card-solid)" }}
                animationDuration={1100} animationBegin={i * 150} {...chartMotion()} />
            ))}
          </AreaChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- Activity heatmap

const DAY_MS = 86_400_000;
const isoDay = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const parseDay = (s: string) => { const [y, m, d] = s.slice(0, 10).split("-").map(Number); return new Date(y, m - 1, d); };

/**
 * Calendar grid of daily counts (GitHub style): one column per week (Monday first), one cell per day, darker = more.
 * Hover shows the day and its count; the summary beside it (total, active days, busiest day) is derived from the same data.
 */
export function ActivityHeatmap({ data, noun = ["item", "items"], hue = "indigo", cell = 18, gap = 4, summary = true }: {
  data: { date: string; count: number }[]; noun?: [string, string]; hue?: HueName; cell?: number; gap?: number; summary?: boolean;
}) {
  const [tip, setTip] = useState<{ x: number; y: number; date: string; count: number } | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const h = HUE[hue];
  const model = useMemo(() => {
    if (!data.length) return null;
    const byDay = new Map(data.map((d) => [d.date.slice(0, 10), d.count]));
    const first = parseDay(data[0].date), last = parseDay(data[data.length - 1].date);
    const start = new Date(first.getTime() - ((first.getDay() + 6) % 7) * DAY_MS); // back to Monday
    const weeks: { date: string; count: number | null }[][] = [];
    for (let t = start.getTime(); t <= last.getTime(); t += 7 * DAY_MS) {
      const col = [];
      for (let k = 0; k < 7; k++) {
        const day = new Date(t + k * DAY_MS);
        const key = isoDay(day);
        col.push({ date: key, count: day < first || day > last ? null : (byDay.get(key) ?? 0) });
      }
      weeks.push(col);
    }
    const max = Math.max(0, ...data.map((d) => d.count));
    const total = data.reduce((s, d) => s + d.count, 0);
    const active = data.filter((d) => d.count > 0).length;
    const busiest = data.reduce((b, d) => (d.count > b.count ? d : b), data[0]);
    const months = weeks.map((w, i) => {
      const d = parseDay(w[0].date);
      const prev = i ? parseDay(weeks[i - 1][0].date) : null;
      return !prev || prev.getMonth() !== d.getMonth() ? d.toLocaleDateString(undefined, { month: "short" }) : "";
    });
    return { weeks, max, total, active, busiest, months };
  }, [data]);
  if (!model) return <p className="py-6 text-center text-sm text-slate-500">No activity yet</p>;
  const level = (c: number) => (c <= 0 ? 0 : Math.max(1, Math.ceil((c / Math.max(1, model.max)) * 4)));
  const shade = ["var(--line)", `${h.c}40`, `${h.c}73`, `${h.c}b3`, h.c];
  const word = (n: number) => (n === 1 ? noun[0] : noun[1]);
  const label = (s: string) => parseDay(s).toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" });
  const days = ["Mon", "", "Wed", "", "Fri", "", ""];
  return (
    <div className="flex flex-wrap items-start gap-x-10 gap-y-5">
      <div ref={box} className="relative" onMouseLeave={() => setTip(null)}
        role="img" aria-label={`${model.total} ${word(model.total)} over ${data.length} days; ${model.active} active days${model.busiest.count ? `; busiest ${label(model.busiest.date)} with ${model.busiest.count}` : ""}.`}>
        <div className="flex" style={{ gap }}>
          <div className="flex flex-col pt-5 text-[10px] text-slate-400" style={{ gap }} aria-hidden>
            {days.map((d, i) => <span key={i} className="pr-1.5 leading-none" style={{ height: cell, lineHeight: `${cell}px` }}>{d}</span>)}
          </div>
          {model.weeks.map((w, wi) => (
            <div key={wi} className="flex flex-col" style={{ gap }} aria-hidden>
              <span className="h-4 whitespace-nowrap text-[10px] leading-4 text-slate-400">{model.months[wi]}</span>
              {w.map((c, di) => (
                <span key={c.date} className={cn("block rounded-[4px] transition-transform duration-fast", c.count != null && "hover:scale-110")}
                  style={{
                    width: cell, height: cell, background: c.count == null ? "transparent" : shade[level(c.count)],
                    animation: c.count == null ? undefined : `fade .4s ease-out ${(wi * 7 + di) * 12}ms both`,
                  }}
                  onMouseEnter={(e) => {
                    if (c.count == null || !box.current) return;
                    const b = box.current.getBoundingClientRect(), r = e.currentTarget.getBoundingClientRect();
                    setTip({ x: r.left - b.left + r.width / 2, y: r.top - b.top, date: c.date, count: c.count });
                  }} />
              ))}
            </div>
          ))}
        </div>
        <div className="mt-3 flex items-center justify-end gap-1.5 text-[10.5px] text-slate-400" aria-hidden>
          Less {shade.map((s, i) => <span key={i} className="h-2.5 w-2.5 rounded-[3px]" style={{ background: s }} />)} More
        </div>
        {tip && (
          <div className="pointer-events-none absolute z-10 -translate-x-1/2 -translate-y-full whitespace-nowrap rounded-md border px-2 py-1 text-[11px] shadow-raised animate-fade"
            style={{ left: tip.x, top: tip.y - 6, background: "var(--raised)", borderColor: "var(--line)", color: "var(--ink)" }}>
            <b className="tabular-nums">{tip.count}</b> {word(tip.count)} <span style={{ color: "var(--mut)" }}>· {label(tip.date)}</span>
          </div>
        )}
      </div>
      {summary && (
        <dl className="grid min-w-[200px] flex-1 grid-cols-2 gap-x-6 gap-y-4 text-sm sm:max-w-sm">
          <div><dt className="text-xs text-slate-500">Total</dt><dd className="figure mt-0.5 text-xl font-semibold text-slate-900"><CountUp value={model.total} /></dd></div>
          <div><dt className="text-xs text-slate-500">Active days</dt><dd className="figure mt-0.5 text-xl font-semibold text-slate-900"><CountUp value={model.active} /><span className="text-sm font-normal text-slate-400"> / {data.length}</span></dd></div>
          <div><dt className="text-xs text-slate-500">Daily average</dt><dd className="figure mt-0.5 text-xl font-semibold text-slate-900">{(model.total / data.length).toFixed(1)}</dd></div>
          <div><dt className="text-xs text-slate-500">Busiest day</dt><dd className="mt-0.5 text-sm font-medium text-slate-900">{model.busiest.count ? <>{label(model.busiest.date)} <span className="text-slate-500">({model.busiest.count})</span></> : "—"}</dd></div>
        </dl>
      )}
    </div>
  );
}
