/** Data and wording for the employee dashboard (design 2026-12-07): own marks, skills over time, monthly results,
 *  summary, activity and simple flag notices. Only results the employee may already see come back from the API. */
import { get, qs } from "@/services/api-client";
import type { MarkPoint } from "@/components/dashboard";

export type Marks = { points: MarkPoint[]; average: number | null; best: number | null; change: number | null };
export type SkillTrend = { skill_id: number; skill: string; first: number; latest: number; change: number; attempts: number;
  series: { month: string; percent: number | null }[] };
export type MonthRow = { month: string; completed: number; passed: number; pass_rate: number | null };
export type Summary = { total_assessments: number; average_marks: number | null; average_percent: number | null;
  highest_percent: number | null; passed: number; failed: number; pending_assessments: number; completed_modules: number;
  total_modules: number; skill_progress: number | null };
export type FlagNotice = { attempt_id: number; assessment: string; at: string; events: number; stage: string;
  outcome_text: string | null; auto_submitted: boolean };
export type ActivityItem = { id: string; kind: string; at: string; title: string; subtitle?: string | null; link?: string | null; user_id?: number | null };
export type ActivityPage = { items: ActivityItem[]; page: number; page_size: number; has_more: boolean };
type Range = { start?: string; end?: string };

export const personalApi = {
  marks: (r: Range) => get<Marks>(`/my/performance/marks${qs(r)}`),
  skills: (r: Range) => get<SkillTrend[]>(`/my/performance/skills${qs(r)}`),
  monthly: (months = 6) => get<MonthRow[]>(`/my/performance/monthly${qs({ months })}`),
  summary: () => get<Summary>("/my/performance/summary"),
  flags: () => get<FlagNotice[]>("/my/flags"),
  activity: (page: number, page_size = 10) => get<ActivityPage>(`/my/activity${qs({ page, page_size })}`),
};

export function trendLabel(change: number | null | undefined): string {
  if (change == null) return "Not enough results yet";
  if (change === 0) return "No change";
  return `${change > 0 ? "Up" : "Down"} ${Math.abs(change)} points`;
}

const STAGE_TEXT: Record<string, string> = { new: "waiting for review", under_review: "under review" };

/** One plain sentence per attempt. Never evidence, severity or the word "cheating". */
export function flagNoticeText(n: FlagNotice): string {
  const auto = "submitted automatically by a security rule";
  if (!n.events) return `${n.assessment} was ${auto}`;
  const head = `${n.events} ${n.events === 1 ? "event was" : "events were"} recorded during ${n.assessment}`;
  const tail = n.outcome_text ?? STAGE_TEXT[n.stage] ?? "reviewed";
  return `${head} — ${tail}${n.auto_submitted ? `. The attempt was ${auto}` : ""}`;
}

export function learningSlices(items: { progress?: { status?: string } | null }[]) {
  const n = (s: string) => items.filter((m) => (m.progress?.status ?? "not_started") === s).length;
  return [{ label: "Completed", value: n("completed") }, { label: "In progress", value: n("in_progress") },
    { label: "Not started", value: items.length - n("completed") - n("in_progress") }];
}

export function skillExtremes(skills: Pick<SkillTrend, "skill" | "latest">[]) {
  if (!skills.length) return { strongest: null, weakest: null };
  const sorted = [...skills].sort((a, b) => b.latest - a.latest);
  return { strongest: sorted[0].skill, weakest: sorted.length > 1 ? sorted[sorted.length - 1].skill : null };
}

/** What a complete profile holds, and where the missing part is filled in (HR sets the department and designation). Skills decide which questions a person gets. */
export function profileSteps(me: { department?: string | null; designation?: string | null } | null | undefined, topics: { level?: number | null; years?: number | null }[]) {
  return [
    { label: "Department", done: !!me?.department, to: null, action: null },
    { label: "Designation", done: !!me?.designation, to: null, action: null },
    { label: "Skills", done: topics.length > 0, to: "/my/expertise", action: "Add your skills" },
    { label: "Level of each skill", done: topics.length > 0 && topics.every((t) => !!t.level), to: "/my/expertise", action: "Set your skill levels" },
    { label: "Years of experience", done: topics.some((t) => t.years != null), to: "/my/expertise", action: "Add your experience" },
  ];
}
