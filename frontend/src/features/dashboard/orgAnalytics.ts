/** Organisation analytics for the admin and manager dashboard (design 2026-12-07). Every figure is computed by
 *  GET /dashboard/analytics within the caller's scope; filters out of scope are refused by the server. */
import { get } from "@/services/api-client";

export const FILTER_KEYS = ["start", "end", "department_id", "designation_id", "user_id", "module_id", "assessment_id"] as const;
export type FilterKey = (typeof FILTER_KEYS)[number];
export type Filters = Partial<Record<FilterKey, string>>;

export type Person = { user_id: number; name: string | null; average_percent: number | null; attempts: number };
export type Analytics = {
  scope: "team" | "organization";
  kpis: { employees: number; active_employees: number; departments: number; modules: number; scheduled: number;
    completed: number; average_percent: number | null; pending_reviews: number; new_flags: number | null };
  trend: { month: string; average_percent: number | null; pass_percent: number; attempts: number }[];
  departments: { id: number | null; name: string; average_percent: number | null; attempts: number; pass_rate: number }[];
  employees: { top: Person[]; needs_improvement: Person[] };
  participation: { month: string; invited: number; attempted: number; rate: number | null }[];
  pass_fail: { passed: number; failed: number };
  modules: { module_id: number; name: string; assigned: number; completed: number; rate: number }[];
  skills: { skill_id: number; skill: string; average_percent: number | null; results: number }[];
  heatmap: { date: string; count: number }[];
  target_percent: number | null;
};

export function analyticsQuery(f: Filters): string {
  const p = new URLSearchParams();
  for (const k of FILTER_KEYS) if (f[k]) p.set(k, f[k]!);
  const s = p.toString();
  return s ? `?${s}` : "";
}

export const fetchAnalytics = (f: Filters) => get<Analytics>(`/dashboard/analytics${analyticsQuery(f)}`);

/** Top performers and people who need support, never the same person twice. */
export function peopleSplit(e: Analytics["employees"] | undefined) {
  if (!e) return { top: [] as Person[], needs: [] as Person[] };
  const topIds = new Set(e.top.map((x) => x.user_id));
  return { top: e.top, needs: e.needs_improvement.filter((x) => !topIds.has(x.user_id)) };
}
