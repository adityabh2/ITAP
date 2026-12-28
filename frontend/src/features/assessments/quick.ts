/** What Quick Create asks, what is still missing, and how a repeating examination becomes an automation rule. */
import type { When } from "@/features/assessment-automation/model";
import type { Targets } from "./studio/Audience";
import type { Cfg } from "./studio/api";

export type Who = "all" | "department" | "designation" | "people";
export type Often = "once" | "weekly" | "fortnightly" | "monthly";
export type AudiencePick = { who: Who; department_ids: number[]; designation_ids: number[]; user_ids: number[]; exclude_user_ids: number[] };
export type Quick = AudiencePick & {
  campaign_id: number | null;
  /** own: everybody gets the questions in question_ids, written or picked by hand. */
  name: string; personal: boolean; skill_ids: number[]; own: boolean; question_ids: number[];
  often: Often; start: "date" | "now"; date: string; time: string; window_hours: number; until: string; approval: boolean;
  /** Monthly, begun on the last day of a short month: 30 April then 31 May, not 30 May. */
  last_day: boolean;
};
export const FREQUENCIES: { key: Often; label: string }[] = [{ key: "once", label: "One time" }, { key: "weekly", label: "Every week" }, { key: "fortnightly", label: "Every two weeks" }, { key: "monthly", label: "Every month" }];

const pad = (n: number) => String(n).padStart(2, "0");
export const isoDay = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;

export const emptyAudience = (): AudiencePick => ({ who: "department", department_ids: [], designation_ids: [], user_ids: [], exclude_user_ids: [] });

export const audienceTargets = (q: AudiencePick): Required<Targets> => ({ department_ids: q.who === "department" ? q.department_ids : [], designation_ids: q.who === "designation" ? q.designation_ids : [],
  user_ids: q.who === "people" ? q.user_ids : [], all_employees: q.who === "all", exclude_user_ids: q.exclude_user_ids });

/** A stored audience as one choice; null when it mixes departments, designations and people. */
export function pickOf(t: Targets): AudiencePick | null {
  const kinds: Who[] = t.all_employees ? ["all"] : [...(t.department_ids.length ? ["department" as const] : []), ...(t.designation_ids.length ? ["designation" as const] : []), ...(t.user_ids.length ? ["people" as const] : [])];
  return kinds.length === 1 ? { who: kinds[0], department_ids: t.department_ids, designation_ids: t.designation_ids, user_ids: t.user_ids, exclude_user_ids: t.exclude_user_ids ?? [] } : null;
}

export function audienceProblem(q: AudiencePick): string | null {
  if (q.who === "department" && !q.department_ids.length) return "Choose at least one department";
  if (q.who === "designation" && !q.designation_ids.length) return "Choose at least one designation";
  if (q.who === "people" && !q.user_ids.length) return "Choose at least one person";
  return null;
}

export function newQuick(): Quick {
  const d = new Date(); d.setDate(d.getDate() + 1);
  return { ...emptyAudience(), campaign_id: null, name: "", personal: true, skill_ids: [], own: false, question_ids: [], often: "once", start: "date", date: isoDay(d), time: "10:00", window_hours: 48, until: "", approval: true, last_day: false };
}

/** The last day of a month that has fewer than 31 days; with 31 the rule already means the last day. */
export function endsMonth(day: string): boolean {
  const d = new Date(`${day}T12:00:00Z`), next = new Date(d.getTime() + 86_400_000);
  return next.getUTCDate() === 1 && d.getUTCDate() < 31;
}

/** The first date decides the weekday, the day of the month and the two-week rhythm. */
export function whenOf(q: Pick<Quick, "often" | "date" | "time" | "until" | "last_day">): When | null {
  if (q.often === "once" || !q.date) return null;
  const d = new Date(`${q.date}T12:00:00Z`);
  return { trigger: q.often, weekday: (d.getUTCDay() + 6) % 7, month_day: q.last_day && endsMonth(q.date) ? 31 : d.getUTCDate(), time: q.time, starts_on: q.date, ends_on: q.until || null };
}

export function ruleBody(q: Quick, cfg: Cfg, template: string) {
  return { ...whenOf(q)!, name: q.name.trim(), template, skill_ids: q.personal ? [] : q.skill_ids, questions: cfg.questions, duration_minutes: cfg.duration_minutes, mode: cfg.mode, unique_papers: cfg.unique_papers, allow_repeats: cfg.allow_repeats,
    window_hours: q.window_hours, prepare_days: 3, reminders_minutes: [1440, 60], needs_approval: q.approval, ...(q.campaign_id ? { exam_campaign_id: q.campaign_id } : {}) };
}

export function quickProblem(step: number, q: Quick, x: { total: number | null; bare: number; short: string | null; minutes: number; questions: number; mine?: boolean }, now = Date.now()): string | null {
  if (step === 0) {
    const missing = audienceProblem(q);
    if (missing) return missing;
    return x.total === null ? "Still counting the people. Try again in a moment." : x.total ? null : "Nobody in this choice can take an examination";
  }
  if (step === 1) {
    if (!q.name.trim()) return "Give the examination a name";
    if (q.own && !q.question_ids.length) return "Write or pick at least one question";
    if (!q.own && !q.personal && !q.skill_ids.length) return "Choose at least one skill";
    if (!q.own && !(x.questions >= 1 && x.questions <= 100)) return "Use 1 to 100 questions";
    if (!(x.minutes >= 5 && x.minutes <= 480)) return "Use 5 to 480 minutes";
    if (x.bare) return "Leave out the people without skills, or complete their profiles first";
    return null;
  }
  if (q.own && q.often !== "once") return "Your own questions can be given one time only. Choose “One time”.";
  if (x.mine && q.often !== "once") return "This template is only yours. Choose a shared one for a repeating examination.";
  // A repeating examination is prepared later, against the questions there are then; it waits and says so when they are missing.
  if (q.often === "once" && x.short) return x.short;
  if (q.start === "now" && q.often === "once") return null;
  if (!q.date) return "Choose a date";
  if (q.often === "once" && new Date(`${q.date}T${q.time}`).getTime() < now) return "That time has passed";
  if (q.often !== "once" && q.until && q.until < q.date) return "The last date is before the first one";
  return null;
}
