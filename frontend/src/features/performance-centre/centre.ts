/** Employee Performance Centre: types and display helpers. Data: backend app/modules/reports/centre.py. */
import type { Tone } from "@/components/ui";

export type Person = { id: number; employee_code: string | null; name: string; email: string; department_id: number | null; department: string | null; designation: string | null };
export type Trend = "improving" | "declining" | "stable" | null;
export type Status = "active" | "pending" | "attention" | "no_exams";
export type EmployeeRow = Person & {
  total: number; completed: number; pending: number; in_progress: number; missed: number; evaluated: number;
  average: number | null; highest: number | null; lowest: number | null; this_week: number | null; last_week: number | null;
  month: number | null; trend: Trend; last_exam_at: string | null; status: Status;
  /** Newest score; official skill level (never the person's own rating); flags are null without integrity access. */
  latest: number | null; verified_level: number | null; verified_skills: number; flags: number | null; flags_open: number | null;
};
export type Page<T> = { items: T[]; total: number; page: number; page_size: number; total_pages: number };
export type EmployeesOut = Page<EmployeeRow> & {
  summary: { employees: number; evaluated: number; average: number | null; completed: number; pending: number; missed: number; attention: number };
  rules: { attention_below: number; attention_missed: number; trend_points: number };
};
export type WeeklyRow = Person & {
  assigned: number; completed: number; pending: number; missed: number; evaluated: number; marks: number; max_marks: number;
  average: number | null; previous: number | null; change: number | null;
};
export type WeeklyOut = Page<WeeklyRow> & { week_start: string; week_end: string; previous_week: string; next_week: string; current_week: string };
export type Cell = { average: number | null; count: number };
export type MatrixOut = Page<Person & { cells: Cell[]; overall: number | null; overall_count: number }> & {
  granularity: "week" | "month" | "quarter"; columns: { start: string; end: string; label: string }[]; overall_label: string;
};
export type HistoryRow = {
  assignment_id: number; instance_id: number; assessment_id: number; examination: string; modules: string[];
  assigned_at: string; scheduled_at: string; closes_at: string; attempted_at: string | null; submitted_at: string | null;
  status: "completed" | "pending" | "missed" | "in_progress"; evaluated: boolean; attempt_id: number | null;
  marks: number | null; total_marks: number | null; percentage: number | null; result: "pass" | "fail" | null; duration_seconds: number | null;
};
export type EmployeeOut = {
  employee: Person & { status: string; joining_date: string | null };
  summary: Omit<EmployeeRow, keyof Person | "last_exam_at"> & { marks: number; max_marks: number };
  weekly: { start: string; label: string; average: number | null; count: number }[];
  monthly: { start: string; label: string; average: number | null; count: number }[];
  modules: { module: string; average: number | null; count: number }[];
  history: Page<HistoryRow>;
};

/** A score as text. A missing score is a dash - never 0%. */
export const pct = (v?: number | null) => (v == null ? "—" : `${Number(v.toFixed(1))}%`);

const HEAT = {
  none: { label: "No evaluated examinations", cls: "bg-slate-50 text-slate-400" },
  excellent: { label: "Excellent (85% and above)", cls: "bg-emerald-100 text-emerald-900" },
  good: { label: "Good (70–84%)", cls: "bg-accent-100 text-accent-900" },
  fair: { label: "Fair (50–69%)", cls: "bg-amber-100 text-amber-900" },
  low: { label: "Low (below 50%)", cls: "bg-red-100 text-red-900" },
} as const;
export type HeatLevel = keyof typeof HEAT;
export const HEAT_LEVELS = Object.entries(HEAT).map(([level, v]) => ({ level: level as HeatLevel, ...v }));

/** Heatmap bucket of a score. The label is read out with the number, so colour is never the only signal. */
export function heat(v?: number | null): { level: HeatLevel; label: string; cls: string } {
  const level: HeatLevel = v == null ? "none" : v >= 85 ? "excellent" : v >= 70 ? "good" : v >= 50 ? "fair" : "low";
  return { level, ...HEAT[level] };
}

export function trendOf(t: Trend): { label: string; tone: Tone; arrow: string } {
  if (t === "improving") return { label: "Improving", tone: "green", arrow: "↑" };
  if (t === "declining") return { label: "Declining", tone: "red", arrow: "↓" };
  if (t === "stable") return { label: "Stable", tone: "slate", arrow: "→" };
  return { label: "Not enough data", tone: "slate", arrow: "" };
}

export function statusOf(s: string): { label: string; tone: Tone } {
  if (s === "attention") return { label: "Needs attention", tone: "red" };
  if (s === "pending") return { label: "Pending exams", tone: "amber" };
  if (s === "active") return { label: "On track", tone: "green" };
  return { label: "No examinations", tone: "slate" };
}

export const HISTORY_STATUS: Record<string, { label: string; tone: Tone }> = {
  completed: { label: "Completed", tone: "green" }, pending: { label: "Pending", tone: "amber" },
  in_progress: { label: "In progress", tone: "blue" as Tone }, missed: { label: "Missed", tone: "red" },
};

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const parts = (iso: string) => iso.slice(0, 10).split("-").map(Number) as [number, number, number];

/** "30 Nov – 6 Dec 2026" from two YYYY-MM-DD dates (no time-zone conversion: these are calendar days). */
export function weekLabel(start: string, end: string): string {
  const [, sm, sd] = parts(start);
  const [ey, em, ed] = parts(end);
  return `${sd} ${MONTHS[sm - 1]} – ${ed} ${MONTHS[em - 1]} ${ey}`;
}

export function shiftMonth(month: string, by: number): string {
  const [y, m] = month.split("-").map(Number);
  const n = y * 12 + (m - 1) + by;
  return `${Math.floor(n / 12)}-${String((n % 12) + 1).padStart(2, "0")}`;
}

export const monthLabel = (month: string) => { const [y, m] = month.split("-").map(Number); return `${MONTHS[m - 1]} ${y}`; };

/** A stored local date-time ("2026-12-01T10:05:00+05:30") as "1 Dec 2026, 10:05" - the organisation's own clock. */
export function when(iso?: string | null, time = true): string {
  if (!iso) return "—";
  const [y, m, d] = parts(iso);
  return `${d} ${MONTHS[m - 1]} ${y}${time ? `, ${iso.slice(11, 16)}` : ""}`;
}

export function duration(seconds?: number | null): string {
  if (seconds == null) return "—";
  const m = Math.floor(seconds / 60), s = seconds % 60;
  return m ? `${m} min${s ? ` ${s} s` : ""}` : `${s} s`;
}
