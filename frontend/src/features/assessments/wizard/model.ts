/**
 * Assessment Studio model: the draft the wizard edits, how it maps to the backend's AssessmentIn body, and the
 * client-side checks shown before publishing. The backend re-validates everything (validate_assessment, the pool
 * and unique-paper capacity checks on /validate and /publish); these checks only surface problems earlier.
 */
export type Settings = Record<string, any>;
export type Targets = { department_ids: number[]; designation_ids: number[]; user_ids: number[] };
export type QuestionMode = "fixed" | "blueprint";
export type QuestionSource = "bank" | "manual" | "ai" | "hybrid";

export type Draft = {
  id: number | null;
  name: string;
  description: string;
  kind: string;
  department_id: number | null;
  mode: "normal" | "proctored";
  targets: Targets;
  settings: Settings;
  /** Wizard-only choices, stored in settings.studio so a saved draft reopens where it was left. */
  focus_skill_ids: number[];
  /** Topics this examination covers (My Expertise names). They help find relevant people; they assign nobody. */
  topics: string[];
  module_ids: number[];
  question_mode: QuestionMode;
  question_source: QuestionSource;
  reminders_text: string;
};

export type StepKey = "basics" | "audience" | "skills" | "questions" | "allocation" | "scoring" | "proctoring" | "schedule" | "review";

export const STEPS: { key: StepKey; title: string; short: string }[] = [
  { key: "basics", title: "Basic details", short: "Basics" },
  { key: "audience", title: "Departments, designations and employees", short: "Audience" },
  { key: "skills", title: "Skills and learning modules", short: "Skills" },
  { key: "questions", title: "Questions", short: "Questions" },
  { key: "allocation", title: "Allocation and validation", short: "Allocation" },
  { key: "scoring", title: "Marks, difficulty and duration", short: "Scoring" },
  { key: "proctoring", title: "Exam mode and proctoring", short: "Exam mode" },
  { key: "schedule", title: "Publication and schedule", short: "Schedule" },
  { key: "review", title: "Final review and publish", short: "Publish" },
];

/** Mirrors DEFAULT_SETTINGS in backend/app/modules/examinations/service.py (the server merges its own defaults). */
export const DEFAULT_SETTINGS: Settings = {
  duration_minutes: 30, pass_percentage: 50, negative_marking: true, max_attempts: 1, navigation: "free",
  shuffle_questions: true, shuffle_options: true, question_ids: [], blueprint: [], paper_mode: "shared",
  lookback_days: 0, retakes_disjoint: true, multi_select: { mode: "exact", wrong_penalty: 1 }, result_policy: "immediate",
  show_correct_answers: true, recording_enabled: false,
  security: {
    block_copy_paste: true, block_right_click: true, require_fullscreen: true,
    snapshot_events: ["tab_switch", "window_blur", "fullscreen_exit", "face_not_visible", "multiple_faces", "camera_obstructed", "camera_lost"],
    snapshot_min_interval_seconds: 10,
    auto_submit: true,  // after two warnings the exam ends (the "submit" step of the policy below)
    policy: {
      tab_switch: ["warn", "final_warn", "submit"], window_blur: ["warn", "final_warn", "submit"],
      fullscreen_exit: ["warn", "warn", "final_warn"], camera_lost: ["warn", "final_warn", "submit"],
      microphone_lost: ["warn", "final_warn", "submit"], multiple_sessions: ["final_warn", "submit"],
    },
  },
  reminders_minutes: [1440, 60, 15],
};

export function emptyDraft(): Draft {
  return {
    id: null, name: "", description: "", kind: "weekly", department_id: null, mode: "proctored",
    targets: { department_ids: [], designation_ids: [], user_ids: [] },
    settings: structuredClone(DEFAULT_SETTINGS),
    focus_skill_ids: [], topics: [], module_ids: [], question_mode: "fixed", question_source: "bank",
    reminders_text: DEFAULT_SETTINGS.reminders_minutes.join(", "),
  };
}

/** Server assessment (AssessmentOut) → draft. */
export function fromServer(a: any): Draft {
  const s: Settings = { ...DEFAULT_SETTINGS, ...(a.settings ?? {}) };
  const studio = s.studio ?? {};
  const mode: QuestionMode = s.question_ids?.length ? "fixed" : s.blueprint?.length ? "blueprint" : (studio.question_mode ?? "fixed");
  return {
    id: a.id, name: a.name ?? "", description: a.description ?? "", kind: a.kind ?? "weekly", department_id: a.department_id ?? null,
    mode: a.mode === "proctored" ? "proctored" : "normal",
    targets: {
      department_ids: a.targets?.department_ids ?? [], designation_ids: a.targets?.designation_ids ?? [], user_ids: a.targets?.user_ids ?? [],
    },
    settings: s,
    focus_skill_ids: studio.focus_skill_ids ?? [], topics: studio.topics ?? [], module_ids: studio.module_ids ?? [],
    question_mode: mode, question_source: studio.question_source ?? "bank",
    reminders_text: (s.reminders_minutes ?? []).join(", "),
  };
}

/** Parse "1440, 60, 15" → [1440, 60, 15]; null when any entry is not a non-negative whole number. */
export function parseMinutes(s: string): number[] | null {
  const parts = s.split(/[,\s]+/).filter(Boolean);
  const nums = parts.map(Number);
  return nums.every((n) => Number.isInteger(n) && n >= 0) ? nums : null;
}

/** Draft → AssessmentIn body for POST/PUT /assessments. */
export function toBody(d: Draft, step?: StepKey) {
  const s = d.settings;
  const sec = s.security ?? {};
  const settings: Settings = {
    ...s,
    duration_minutes: Number(s.duration_minutes), pass_percentage: Number(s.pass_percentage), max_attempts: Number(s.max_attempts),
    lookback_days: Number(s.lookback_days ?? 0),
    reminders_minutes: parseMinutes(d.reminders_text) ?? [],
    question_ids: d.question_mode === "fixed" ? s.question_ids ?? [] : [],
    blueprint: d.question_mode === "blueprint" ? (s.blueprint ?? []).map((r: any) => ({ ...r, count: Number(r.count) })) : [],
    multi_select: { ...s.multi_select, wrong_penalty: Number(s.multi_select?.wrong_penalty ?? 1) },
    security: { ...sec, snapshot_min_interval_seconds: Number(sec.snapshot_min_interval_seconds ?? 10) },
    recording_enabled: d.mode === "proctored" ? !!s.recording_enabled : false,
    timezone: s.timezone || undefined,
    studio: {
      focus_skill_ids: d.focus_skill_ids, topics: d.topics ?? [], module_ids: d.module_ids, question_mode: d.question_mode,
      question_source: d.question_source, ...(step ? { step } : {}),
    },
  };
  return {
    name: d.name.trim(), description: d.description.trim() || null, kind: d.kind, department_id: d.department_id,
    mode: d.mode, is_template: false, settings, targets: d.targets,
  };
}

export type Issue = { step: StepKey; message: string; blocking: boolean };

export const blueprintTotal = (rules: any[] = []) => rules.reduce((n, r) => n + (Number(r.count) || 0), 0);

/** Everything that would stop (blocking) or weaken (warning) a publish, grouped by the step that fixes it. */
export function issues(d: Draft, ctx: { schedules?: number; validation?: { ok: boolean; message?: string | null } | null } = {}): Issue[] {
  const out: Issue[] = [];
  const s = d.settings;
  const err = (step: StepKey, message: string) => out.push({ step, message, blocking: true });
  const warn = (step: StepKey, message: string) => out.push({ step, message, blocking: false });

  if (!d.name.trim()) err("basics", "Give the assessment a name");
  if (d.name.trim().length > 200) err("basics", "The name must be 200 characters or fewer");

  const t = d.targets;
  if (!t.department_ids.length && !t.designation_ids.length && !t.user_ids.length) {
    err("audience", "Choose at least one department, designation or employee to take the assessment");
  }

  if (d.question_mode === "fixed") {
    if (!(s.question_ids ?? []).length) err("questions", "Add at least one question to the fixed list");
  } else {
    const rules = s.blueprint ?? [];
    if (!rules.length) err("questions", "Add at least one blueprint rule");
    if (rules.some((r: any) => !(Number(r.count) >= 1))) err("questions", "Every blueprint rule needs a count of at least 1");
    if (rules.some((r: any) => r.scope === "own_modules") && s.paper_mode !== "unique") {
      err("allocation", "Own-module rules need unique papers");
    }
  }

  if (s.paper_mode === "unique" && d.question_mode !== "blueprint") err("allocation", "Unique papers need a blueprint, not a fixed question list");
  const lb = Number(s.lookback_days ?? 0);
  if (!(Number.isInteger(lb) && lb >= 0 && lb <= 3650)) err("allocation", "Look-back must be 0–3650 days");
  if (ctx.validation && ctx.validation.ok === false) err("allocation", ctx.validation.message || "The last validation failed: the question pool cannot serve this assessment");

  const dur = Number(s.duration_minutes);
  if (!(Number.isInteger(dur) && dur >= 1 && dur <= 600)) err("scoring", "Duration must be a whole number between 1 and 600 minutes");
  const pass = Number(s.pass_percentage);
  if (!(s.pass_percentage !== "" && pass >= 0 && pass <= 100)) err("scoring", "Pass percentage must be between 0 and 100");
  const att = Number(s.max_attempts);
  if (!(Number.isInteger(att) && att >= 1 && att <= 20)) err("scoring", "Max attempts must be between 1 and 20");
  if (s.multi_select?.mode === "partial" && !(Number(s.multi_select?.wrong_penalty) >= 0)) err("scoring", "The wrong-option penalty cannot be negative");

  if (d.mode === "proctored") {
    const iv = Number(s.security?.snapshot_min_interval_seconds ?? 10);
    if (!(iv >= 1)) err("proctoring", "Snapshot interval must be at least 1 second");
  }

  if (parseMinutes(d.reminders_text) === null) err("schedule", "Reminders must be a comma-separated list of minutes, e.g. 1440, 60, 15");
  if (ctx.schedules === 0) warn("schedule", "No schedule yet: publishing creates no sessions until you add one");
  return out;
}

export const stepIndex = (k: StepKey) => STEPS.findIndex((s) => s.key === k);

/** Difficulty mix of a list of questions (or blueprint rules with counts). */
export function difficultyMix(items: { difficulty?: string | null; count?: number }[]) {
  const mix: Record<string, number> = { easy: 0, medium: 0, hard: 0, any: 0 };
  for (const i of items) mix[i.difficulty && i.difficulty in mix ? i.difficulty : "any"] += i.count ?? 1;
  return mix;
}
