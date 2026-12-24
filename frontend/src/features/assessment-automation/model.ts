/** Assessment automation: standing rules, and the examinations TALVO prepares from them. */
import type { Tone } from "@/components/ui";
import type { Targets } from "@/features/assessments/studio/Audience";

export type Trigger = "joining" | "weekly" | "fortnightly" | "monthly";
/** The occasions of a rule. Every two weeks is counted from the first date. */
export type When = { trigger: Trigger; weekday: number; month_day: number; time: string; starts_on: string | null; ends_on: string | null };
export type RuleConfig = {
  template: string; skill_ids: number[]; questions: number | null; duration_minutes: number | null; mode: "normal" | "proctored";
  result_policy: "immediate" | "after_close" | "manual" | null; unique_papers: boolean; allow_repeats: boolean; weekday: number; month_day: number;
  open_after_days: number; prepare_days: number; time: string; window_hours: number; reminders_minutes: number[]; starts_on: string | null; ends_on: string | null;
};
export type Rule = {
  id: number; name: string; trigger: Trigger; is_active: boolean; needs_approval: boolean; targets: Targets; config: RuleConfig; template_name: string | null;
  people: number; audience: string; skills: string[]; created_by: string | null; next_opens_at: string | null; next_prepared_at: string | null;
  /** The next six dates, with what was skipped or already prepared. */
  upcoming?: { day: string; opens_at: string; skipped: boolean; run_id: number | null; status: RunStatus | null }[]; finished?: boolean;
  waiting_for_profile: number; last_run: { id: number; status: RunStatus; opens_at: string } | null;
};
export type RuleDraft = RuleConfig & Required<Targets> & { name: string; trigger: Trigger; needs_approval: boolean };
export type RunStatus = "needs_approval" | "short" | "approved" | "published" | "dismissed" | "expired" | "failed";
export type Run = {
  id: number; rule_id: number; rule: string; trigger: Trigger; needs_approval: boolean; status: RunStatus; opens_at: string; closes_at: string; message: string | null;
  people: number; included: number; questions: number | null; duration_minutes: number | null; mode: "normal" | "proctored"; assessment_id: number | null;
  campaign_status: string | null; decided_by: string | null; decided_at: string | null; created_at: string;
};
export type RunDetail = Run & {
  skills: string[]; personal: boolean;
  list: { user_id: number; name: string; department: string | null; designation: string | null; topics: string[]; included: boolean; ready: boolean }[];
};
export type Notices = { notify_open: boolean; closing_soon_hours: number; joiners_into_open: boolean };
export type Overview = { rules: number; active: number; needs_approval: number; short: number; failed: number; published: number; exams: number; notices: Notices };

export const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
export const TRIGGERS: { key: Trigger; label: string; hint: string }[] = [
  { key: "joining", label: "When someone joins", hint: "Once for each new employee, when their account is active" },
  { key: "weekly", label: "Every week", hint: "On the weekday you choose" },
  { key: "fortnightly", label: "Every two weeks", hint: "Exactly 14 days apart, from the first date" },
  { key: "monthly", label: "Every month", hint: "On the day of the month you choose" },
];
export const RUN: Record<RunStatus, { label: string; tone: Tone }> = {
  needs_approval: { label: "Waiting for approval", tone: "amber" }, short: { label: "Not ready", tone: "red" }, approved: { label: "Being created", tone: "blue" },
  published: { label: "Scheduled", tone: "green" }, dismissed: { label: "Skipped", tone: "slate" }, expired: { label: "Not approved in time", tone: "slate" }, failed: { label: "Failed", tone: "red" },
};

export const NEW_RULE: RuleDraft = {
  name: "", trigger: "monthly", needs_approval: true, department_ids: [], designation_ids: [], user_ids: [], all_employees: false, exclude_user_ids: [],
  template: "custom", skill_ids: [], questions: null, duration_minutes: null, mode: "proctored", result_policy: null, unique_papers: false, allow_repeats: false,
  weekday: 0, month_day: 1, open_after_days: 2, prepare_days: 3, time: "10:00", window_hours: 48, reminders_minutes: [1440, 60], starts_on: null, ends_on: null,
};
export const draftFrom = (r: Rule): RuleDraft => ({
  ...NEW_RULE, ...r.config, ...r.targets, all_employees: !!r.targets.all_employees, exclude_user_ids: r.targets.exclude_user_ids ?? [],
  name: r.name, trigger: r.trigger, needs_approval: r.needs_approval,
});

const ordinal = (n: number) => `${n}${n % 100 >= 11 && n % 100 <= 13 ? "th" : ["th", "st", "nd", "rd"][n % 10] ?? "th"}`;
/** When the rule acts, as a sentence. */
export function whenText(trigger: Trigger, c: Pick<RuleConfig, "weekday" | "month_day" | "open_after_days" | "time"> & { starts_on?: string | null }): string {
  if (trigger === "fortnightly") return c.starts_on ? `Every second ${DAYS[(new Date(`${c.starts_on}T12:00:00Z`).getUTCDay() + 6) % 7]} at ${c.time}` : `Every two weeks at ${c.time}`;
  if (trigger === "weekly") return `Every ${DAYS[c.weekday]} at ${c.time}`;
  if (trigger === "monthly") return `${c.month_day > 28 ? "Last days" : "The " + ordinal(c.month_day)} of every month at ${c.time}`.replace("Last days of", `The ${ordinal(c.month_day)} (or last day) of`);
  return c.open_after_days ? `${c.open_after_days} ${c.open_after_days === 1 ? "day" : "days"} after joining, at ${c.time}` : `On the day of joining, at ${c.time}`;
}

/** The first thing missing from a rule, or null when it can be saved. */
export function ruleProblem(d: RuleDraft): string | null {
  if (!d.name.trim()) return "Give the rule a name";
  if (!d.all_employees && !d.department_ids.length && !d.designation_ids.length && !d.user_ids.length) return "Choose who this is for";
  if (d.trigger === "fortnightly" && !d.starts_on) return "Choose the first date";
  if (d.starts_on && d.ends_on && d.ends_on < d.starts_on) return "The last date is before the first one";
  if (d.questions !== null && (d.questions < 1 || d.questions > 100)) return "Questions must be between 1 and 100";
  if (d.duration_minutes !== null && (d.duration_minutes < 5 || d.duration_minutes > 480)) return "The duration must be between 5 and 480 minutes";
  if (d.window_hours < 1 || d.window_hours > 336) return "The examination can stay open for 1 to 336 hours";
  return null;
}

export const REMINDERS: { minutes: number; label: string }[] = [
  { minutes: 2880, label: "2 days before" }, { minutes: 1440, label: "1 day before" }, { minutes: 60, label: "1 hour before" }, { minutes: 15, label: "15 minutes before" },
];
