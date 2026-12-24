/** The dashboard's figures (GET /dashboard/home, section `summary`) and the small sums made from them. */
import type { SkillBand } from "./charts";

export const FILTER_KEYS = ["start", "end", "department_id", "designation_id", "user_id", "skill_id"] as const;
export type FilterKey = (typeof FILTER_KEYS)[number];
export type Filters = Partial<Record<FilterKey, string>>;

export type Period = { start: string; label: string; average: number | null; count: number; assigned: number; completed: number; missed: number };
export type Summary = {
  period: { start: string; end: string; days: number };
  kpis: { employees: number; active_employees: number; examinations: number; conducted: number; completed: number; completion_rate: number | null;
    upcoming: number; average: number | null; evaluated: number; attention: number };
  previous: { start: string; end: string; conducted: number; completed: number; average: number | null; evaluated: number };
  activity: Record<"scheduled" | "available" | "in_progress" | "completed" | "missed", number>;
  distribution: { label: string; count: number }[]; pass_fail: { passed: number; failed: number };
  weekly: Period[]; monthly: Period[];
  departments: { department: string; average: number | null; evaluated: number; assigned: number; completed: number; completion: number | null }[];
  skills: SkillBand[];
  progress: { label: string; improved: number; steady: number; fell: number }[];
  flags: { total: number; pending_review: number } | null;
  flag_weeks: { start: string; label: string; raised: number; reviewed: number }[] | null;
};

/** The figures shown to people who may not open results (from section `analytics`). */
export type BasicKpis = { employees: number; active_employees: number; completed: number; average_percent: number | null; pending_reviews: number };

export function homeQuery(f: Filters, sections: string[]): string {
  const p = new URLSearchParams();
  for (const k of FILTER_KEYS) if (f[k]) p.set(k, f[k]!);
  p.set("sections", sections.join(","));
  return `?${p}`;
}

/** Change against the period before, or null when either side has nothing to compare. */
export function change(now: number | null | undefined, before: number | null | undefined): number | null {
  return now == null || before == null ? null : Math.round((now - before) * 10) / 10;
}

/** Assigned examinations that are neither finished nor missed. */
export const openOf = (p: Pick<Period, "assigned" | "completed" | "missed">) => Math.max(0, p.assigned - p.completed - p.missed);

/** Share completed of the examinations whose time is over; null (no bar) when none is over yet. */
export function completionOf(p: Pick<Period, "completed" | "missed">): number | null {
  const over = p.completed + p.missed;
  return over ? Math.round((p.completed / over) * 1000) / 10 : null;
}
