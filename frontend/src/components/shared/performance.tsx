/** Helpers shared by the work / goals / performance / development pages. */
import { CHART_TOKENS } from "@/styles/tokens";
import { ArrowDownRight, ArrowRight, ArrowUpRight, ExternalLink } from "lucide-react";
import type { ReactNode } from "react";
import { Badge, LevelPips, Table, TBody, Td, Th, THead, type Tone } from "@/components/ui";
import { cn, PROFICIENCY, RATING_LABELS, titleCase } from "@/utils";

export const WORK_STATUSES = [
  "not_started", "in_progress", "blocked", "on_hold", "awaiting_verification", "verified", "completed", "cancelled",
] as const;
/** Statuses an assignee may set directly (completion goes through "Submit for verification"). */
export const EMPLOYEE_WORK_STATUSES = ["not_started", "in_progress", "blocked", "on_hold"] as const;
export const ACTIVE_WORK = ["not_started", "in_progress", "blocked", "on_hold"];
export const CLOSED_WORK = ["verified", "completed", "cancelled"];

export const PRIORITIES = ["low", "medium", "high", "critical"] as const;
const PRIORITY_TONE: Record<string, Tone> = { low: "slate", medium: "blue", high: "amber", critical: "red" };
export function PriorityBadge({ priority }: { priority?: string | null }) {
  if (!priority) return <span className="text-slate-400">—</span>;
  return <Badge tone={PRIORITY_TONE[priority] ?? "slate"}>{titleCase(priority)}</Badge>;
}

export const DIFFICULTY = ["", "Easy", "Normal", "Hard"];

export const QUALITY_DESCRIPTIONS = [
  "",
  "Poor — does not meet the acceptance criteria; significant rework was needed",
  "Fair — meets some criteria; noticeable issues remain",
  "Good — meets the acceptance criteria with minor issues",
  "Very good — fully meets the criteria with solid execution",
  "Excellent — exceeds the criteria; exemplary, reusable work",
];

export function QualityValue({ value }: { value?: number | null }) {
  if (value == null) return <span className="text-slate-400">—</span>;
  return <span className="tabular-nums">{value}/5</span>;
}

export const GOAL_TYPES = ["monthly", "quarterly", "technical", "learning", "job", "department"] as const;
export const GOAL_STATUSES = ["active", "submitted", "verified", "missed", "cancelled"] as const;

export const ACTIVITY_TYPES = ["learning", "documentation", "mentoring", "practice", "session", "assessment", "supervised_work"] as const;

export const COMPONENT_LABELS: Record<string, string> = {
  skills: "Skills & competencies",
  work: "Verified work",
  goals: "Goals & targets",
  assessments: "Assessments",
  learning: "Learning",
};

export const ratingLabel = (n?: number | null) => (n ? RATING_LABELS[n] ?? String(n) : null);

export function RatingBadge({ rating, label }: { rating?: number | null; label?: string | null }) {
  if (!rating) return <span className="text-slate-400">—</span>;
  const tone: Tone = rating >= 4 ? "green" : rating === 3 ? "teal" : rating === 2 ? "amber" : "red";
  return <Badge tone={tone}>{rating} · {label ?? ratingLabel(rating)}</Badge>;
}

export const num = (v?: number | null, d = 1) => (v == null ? "—" : Number(v).toFixed(d).replace(/\.0+$/, ""));

/** "2026-11" → "Nov 2026" */
export function monthLabel(m?: string | null) {
  if (!m) return "—";
  const [y, mo] = m.split("-").map(Number);
  if (!y || !mo) return m;
  return new Intl.DateTimeFormat("en-IN", { month: "short", year: "numeric", timeZone: "UTC" }).format(new Date(Date.UTC(y, mo - 1, 1)));
}

export const todayIso = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};

export function isHttpUrl(s: string) {
  return /^https?:\/\/\S+$/i.test(s.trim());
}

export function EvidenceLink({ url, children }: { url: string; children?: ReactNode }) {
  return (
    <a href={url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 break-all text-accent-700 hover:underline">
      {children ?? url} <ExternalLink className="h-3 w-3 shrink-0" />
    </a>
  );
}

export function Trend({ trend }: { trend?: string | null }) {
  if (!trend) return <span className="text-slate-400">—</span>;
  if (trend === "up") return <span className="inline-flex items-center gap-0.5 text-xs text-emerald-700"><ArrowUpRight className="h-3.5 w-3.5" />Up</span>;
  if (trend === "down") return <span className="inline-flex items-center gap-0.5 text-xs text-red-700"><ArrowDownRight className="h-3.5 w-3.5" />Down</span>;
  return <span className="inline-flex items-center gap-0.5 text-xs text-slate-500"><ArrowRight className="h-3.5 w-3.5" />Flat</span>;
}

export function LevelText({ level }: { level?: number | null }) {
  if (!level) return <span className="text-slate-400">Unrated</span>;
  return <span>{level} · {PROFICIENCY[level]}</span>;
}

export function GapBadge({ gap }: { gap?: number | null }) {
  if (!gap) return <Badge tone="green">None</Badge>;
  return <Badge tone={gap >= 2 ? "red" : "amber"}>−{gap}</Badge>;
}

/** Read-only skill matrix (rows from /employees/{id}/skills). */
export function SkillMatrixTable({ rows, renderAction }: { rows: any[]; renderAction?: (r: any) => ReactNode }) {
  return (
    <Table>
      <THead>
        <Th>Skill</Th><Th>Required vs current</Th><Th>Self</Th><Th>Manager</Th><Th>Gap</Th>
        <Th>Assessment indicator</Th><Th>Verified work</Th><Th>Trend</Th>{renderAction && <Th />}
      </THead>
      <TBody>
        {rows.map((r) => (
          <tr key={r.skill_id}>
            <Td className="font-medium text-slate-900">
              {r.skill}
              {r.required_source && <div className="text-[11px] font-normal text-slate-500">Required by {r.required_source}</div>}
            </Td>
            <Td>
              <div className="flex items-center gap-2">
                <LevelPips value={r.current_level} required={r.required_level} />
                <span className="text-xs text-slate-500 whitespace-nowrap">
                  {r.current_level ?? "–"} / {r.required_level ?? "n/a"}
                </span>
              </div>
            </Td>
            <Td>{r.self_rating ?? <span className="text-slate-400">—</span>}</Td>
            <Td>{r.manager_rating ?? <span className="text-slate-400">—</span>}</Td>
            <Td>{r.required_level ? <GapBadge gap={r.gap} /> : <span className="text-slate-400">—</span>}</Td>
            <Td className="text-xs">
              {r.assessment_indicator ? (
                <span>Level {r.assessment_indicator} <span className="text-slate-500">(indicative, based on {r.assessment_evidence_count} assessments)</span></span>
              ) : r.assessment_evidence_count ? (
                <span className="text-slate-500">{r.assessment_evidence_count} assessment(s) — not enough for an indicator</span>
              ) : <span className="text-slate-400">No assessments</span>}
            </Td>
            <Td className="text-xs">
              {r.verified_work_count ? <span>{r.verified_work_count} task(s), avg quality {num(r.verified_work_quality, 2)}/5</span> : <span className="text-slate-400">None</span>}
            </Td>
            <Td><Trend trend={r.trend} /></Td>
            {renderAction && <Td className="whitespace-nowrap text-right">{renderAction(r)}</Td>}
          </tr>
        ))}
      </TBody>
    </Table>
  );
}

/** 1–5 segmented picker. */
export function ScalePicker({ value, onChange, labels, disabled }: {
  value?: number | null; onChange: (v: number) => void; labels?: string[]; disabled?: boolean;
}) {
  return (
    <div className="inline-flex overflow-hidden rounded-md border border-slate-300" role="radiogroup">
      {[1, 2, 3, 4, 5].map((n) => (
        <button key={n} type="button" role="radio" aria-checked={value === n} disabled={disabled}
          title={labels?.[n]}
          className={cn("h-8 w-9 border-l border-slate-300 text-sm first:border-l-0 disabled:opacity-60",
            value === n ? "bg-navy-900 text-white" : "bg-white text-slate-700 hover:bg-slate-50")}
          onClick={() => onChange(n)}>
          {n}
        </button>
      ))}
    </div>
  );
}

/** Group an array by a key function, preserving first-seen order. */
export function groupBy<T>(items: T[], key: (t: T) => string): [string, T[]][] {
  const m = new Map<string, T[]>();
  for (const it of items) {
    const k = key(it);
    if (!m.has(k)) m.set(k, []);
    m.get(k)!.push(it);
  }
  return [...m.entries()];
}

/** Chart colours for the performance pages: the first two series tokens (see src/styles/tokens.ts). */
export const CHART = { primary: CHART_TOKENS.c1, accent: CHART_TOKENS.c2, grid: CHART_TOKENS.grid, axis: CHART_TOKENS.axis };
