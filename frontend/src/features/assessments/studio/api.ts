/**
 * Exam Studio data: exam templates (GET/POST/PUT/DELETE /assessment-templates…) and helpers shared by the Exam
 * Creation Home, the Template Library, the template dialogs and the five-step builder.
 */
import { useQuery } from "@tanstack/react-query";
import { get, post, qs } from "@/services/api-client";

export type TabRule = "end_now" | "end_third" | "warn_only";
export type Sec = {
  require_camera: boolean; require_microphone: boolean; require_fullscreen: boolean; block_copy_paste: boolean;
  block_right_click: boolean; tab_switch: TabRule; snapshots: boolean; manual_review: boolean; grace_seconds: number;
};
export type QType = "single" | "multiple" | "true_false" | "scenario" | "situation";
export type Level = "foundation" | "intermediate" | "advanced" | "expert";
export type Mix = Record<"easy" | "medium" | "hard", number>;

/** Exam level → difficulty mix (same table as the server's assessments/levels.py). */
export const LEVELS: { key: Level; label: string; hint: string; mix: Mix }[] = [
  { key: "foundation", label: "Foundation", hint: "Mostly easy", mix: { easy: 0.6, medium: 0.3, hard: 0.1 } },
  { key: "intermediate", label: "Intermediate", hint: "Mostly medium", mix: { easy: 0.3, medium: 0.5, hard: 0.2 } },
  { key: "advanced", label: "Advanced", hint: "More hard questions", mix: { easy: 0.15, medium: 0.45, hard: 0.4 } },
  { key: "expert", label: "Expert", hint: "Mostly hard", mix: { easy: 0.05, medium: 0.35, hard: 0.6 } },
];
export const levelLabel = (l: Level) => LEVELS.find((x) => x.key === l)?.label ?? "Intermediate";
export const levelMix = (l: Level): Mix => ({ ...(LEVELS.find((x) => x.key === l) ?? LEVELS[1]).mix });
/** The level whose mix this is, or null when the sliders were moved away from every level ("Custom mix"). */
export function levelOfMix(m: Mix): Level | null {
  const hit = LEVELS.find((x) => (["easy", "medium", "hard"] as const).every((d) => Math.abs((m[d] ?? 0) - x.mix[d]) < 0.001));
  return hit?.key ?? null;
}
/** A designation's suggestion applies only while the administrator has not chosen a level themselves. */
export const suggestLevel = (cur: { level: Level; touched: boolean }, suggested: Level | null): Level =>
  cur.touched || !suggested ? cur.level : suggested;

/** Every setting a template carries (and the builder edits per exam). */
export type Cfg = {
  questions: number; duration_minutes: number; pass_percentage: number; mode: "normal" | "proctored";
  max_attempts: number; result_policy: "immediate" | "after_close" | "manual"; show_correct_answers: boolean;
  mix_shares: Record<"easy" | "medium" | "hard", number>; qtypes: QType[]; negative_marking: boolean;
  shuffle_questions: boolean; shuffle_options: boolean; navigation: "free" | "sequential" | "locked";
  multi_select: "exact" | "partial"; instructions: string; unique_papers: boolean; window_hours: number;
  skill_ids: number[]; security: Sec; level: Level; allow_repeats: boolean;
};

export type Template = Cfg & {
  id: number; key: string; scope: "system" | "organization" | "personal"; builtin: boolean; standard?: boolean; name: string; category: string;
  icon: string; description: string; version: number; customised: boolean; is_archived: boolean; usage_count: number;
  last_used_at: string | null; mine: boolean; kind: string; difficulty: "Easy" | "Balanced" | "Challenging";
  mix: Record<"easy" | "medium" | "hard", number>; updated_at: string; best_for: string;
};

export type Pool = { skill_id: number; skill: string; total: number; by_difficulty: Record<string, number>; by_type: Record<string, number> };
export type PoolQuestion = { id: number; title: string; qtype: QType; difficulty: string; marks: number; skill: string | null; source: string };

export const CATEGORIES: { key: string; label: string }[] = [
  { key: "", label: "All" }, { key: "knowledge", label: "Knowledge" }, { key: "skills", label: "Skills" },
  { key: "technical", label: "Technical" }, { key: "modules", label: "Modules" }, { key: "onboarding", label: "Onboarding" },
  { key: "compliance", label: "Compliance" }, { key: "general", label: "General" },
];
export const categoryLabel = (k: string) => CATEGORIES.find((c) => c.key === k)?.label ?? "General";

export const QTYPES: { key: QType; label: string }[] = [
  { key: "single", label: "Single choice" }, { key: "multiple", label: "Multiple choice" }, { key: "true_false", label: "True / False" },
  { key: "scenario", label: "Scenario" }, { key: "situation", label: "Situation" },
];
export const qtypeLabel = (k: string) => QTYPES.find((q) => q.key === k)?.label ?? k;

export const SCOPES = { system: "System", organization: "Organization", personal: "My template" } as const;

/** Card accent per category: gradient for the icon tile and a soft ring. */
export const TONES: Record<string, { tile: string; soft: string; text: string }> = {
  knowledge: { tile: "from-indigo-500 to-violet-500", soft: "bg-indigo-50", text: "text-indigo-700" },
  skills: { tile: "from-violet-500 to-fuchsia-500", soft: "bg-violet-50", text: "text-violet-700" },
  technical: { tile: "from-sky-500 to-indigo-500", soft: "bg-sky-50", text: "text-sky-700" },
  modules: { tile: "from-teal-500 to-emerald-500", soft: "bg-teal-50", text: "text-teal-700" },
  onboarding: { tile: "from-amber-400 to-orange-500", soft: "bg-amber-50", text: "text-amber-700" },
  compliance: { tile: "from-rose-500 to-red-500", soft: "bg-rose-50", text: "text-rose-700" },
  general: { tile: "from-slate-600 to-navy-800", soft: "bg-slate-100", text: "text-slate-700" },
};
export const tone = (c: string) => TONES[c] ?? TONES.general;

export const templatesKey = ["assessment-templates"] as const;

export function useTemplateList(params: { scope?: string; category?: string; q?: string; archived?: boolean } = {}, enabled = true) {
  return useQuery({
    queryKey: [...templatesKey, params], enabled, staleTime: 30_000,
    queryFn: () => get<Template[]>(`/assessment-templates${qs({ scope: params.scope || undefined, category: params.category || undefined,
      q: params.q?.trim() || undefined, archived: params.archived ? "true" : undefined })}`),
  });
}

export function usePool(skillIds: number[], qtypes: QType[], enabled = true) {
  const s = skillIds.join(","), t = qtypes.join(",");
  return useQuery({
    queryKey: ["skill-pool", s, t], enabled: enabled && skillIds.length > 0,
    queryFn: () => get<Pool[]>(`/assessment-templates/skill-pool${qs({ skill_ids: s, qtypes: t || undefined })}`),
  });
}

export function usePoolQuestions(skillIds: number[], qtypes: QType[], enabled = true) {
  const s = skillIds.join(","), t = qtypes.join(",");
  return useQuery({
    queryKey: ["pool-questions", s, t], enabled: enabled && skillIds.length > 0,
    queryFn: () => get<PoolQuestion[]>(`/assessment-templates/pool-questions${qs({ skill_ids: s, qtypes: t || undefined })}`),
  });
}

/** Template → editable config (a deep copy). */
export function toCfg(t: Template): Cfg {
  return structuredClone({
    questions: t.questions, duration_minutes: t.duration_minutes, pass_percentage: t.pass_percentage, mode: t.mode,
    max_attempts: t.max_attempts, result_policy: t.result_policy, show_correct_answers: t.show_correct_answers,
    mix_shares: t.mix_shares, qtypes: t.qtypes, negative_marking: t.negative_marking, shuffle_questions: t.shuffle_questions,
    shuffle_options: t.shuffle_options, navigation: t.navigation, multi_select: t.multi_select, instructions: t.instructions,
    unique_papers: t.unique_papers, window_hours: t.window_hours, skill_ids: t.skill_ids, security: t.security,
    level: t.level ?? "intermediate", allow_repeats: !!t.allow_repeats,
  });
}

/** Proctored switches every check on, warns twice and ends the examination on the third time; each can be changed after. */
export function proctoredSecurity(s: Cfg["security"]): Cfg["security"] {
  return { ...s, require_camera: true, require_microphone: true, snapshots: true, require_fullscreen: true, block_copy_paste: true,
    block_right_click: true, manual_review: true, tab_switch: "end_third" };
}

/** Config → API body fields (shared by template saves and exam creation). */
export function cfgBody(c: Cfg) {
  const { mix_shares, ...rest } = c;
  return { ...rest, mix: mix_shares };
}

/** Questions per difficulty for a config, by the server's rule: what rounding leaves goes to the largest remainders. */
export function mixCounts(c: Pick<Cfg, "questions" | "mix_shares">) {
  const bands = ["easy", "medium", "hard"] as const;
  const out = { easy: 0, medium: 0, hard: 0 };
  const whole = bands.reduce((n, d) => n + (c.mix_shares[d] ?? 0), 0) || 1;
  const exact = (d: (typeof bands)[number]) => ((c.mix_shares[d] ?? 0) / whole) * c.questions;
  for (const d of bands) out[d] = Math.floor(exact(d) + 1e-9);
  const rest = (d: (typeof bands)[number]) => Math.round((exact(d) - Math.floor(exact(d) + 1e-9)) * 1e6);
  [...bands].sort((a, b) => rest(b) - rest(a) || (c.mix_shares[b] ?? 0) - (c.mix_shares[a] ?? 0))
    .slice(0, c.questions - out.easy - out.medium - out.hard).forEach((d) => { out[d] += 1; });
  return out;
}

export function difficultyOf(mix: Cfg["mix_shares"]): "Easy" | "Balanced" | "Challenging" {
  const s = (mix.easy ?? 0) + 2 * (mix.medium ?? 0) + 3 * (mix.hard ?? 0);
  return s < 1.75 ? "Easy" : s < 2.15 ? "Balanced" : "Challenging";
}

/** Who the exam is for, as every server check and the creation itself receive it. */
export type Audience = { department_ids: number[]; designation_ids: number[]; user_ids: number[]; all_employees?: boolean; exclude_user_ids?: number[] };

export type DesignationProfile = { skills: { id: number; name: string; required_level: number }[]; suggested_level: Level | null; basis: string };
export function useDesignationProfile(designationIds: number[], skillIds: number[]) {
  const d = designationIds.join(","), s = skillIds.join(",");
  return useQuery({
    queryKey: ["designation-profile", d, s], enabled: designationIds.length > 0, staleTime: 60_000,
    queryFn: () => get<DesignationProfile>(`/assessment-templates/designation-profile${qs({ designation_ids: d, skill_ids: s || undefined })}`),
  });
}

export type FixKind = "generate" | "allow_repeats" | "shared_paper" | "lower" | "choose";
export type Precheck = {
  ok: boolean; message: string; needed: number; eligible: number; excluded_seen: number; people: string[]; people_count: number;
  /** Personal papers only: what each topic lacks, and the people nobody can be asked anything about. */
  shortage?: { skill_id: number; skill: string; missing: number; mix: Mix }[]; without_topics?: string[];
  rows: { label: string; missing: number }[]; advice: string[]; fixes: { kind: FixKind; value: number | null; label: string }[];
};
export type PrecheckBody = Partial<ReturnType<typeof cfgBody>> & Audience & { template: string; skill_ids: number[]; personal_topics?: boolean };
export function usePrecheck(body: PrecheckBody | null) {
  return useQuery({
    queryKey: ["exam-precheck", body], enabled: !!body && (body.skill_ids.length > 0 || !!body.personal_topics), staleTime: 10_000,
    queryFn: () => post<Precheck>("/assessment-templates/precheck", body),
  });
}

export type Seen = { question_id: number; seen_by: string[]; count: number };
export function useSeen(questionIds: number[], audience: Audience) {
  const anyone = !!audience.all_employees || audience.department_ids.length + audience.designation_ids.length + audience.user_ids.length > 0;
  return useQuery({
    queryKey: ["question-seen", questionIds, audience], enabled: questionIds.length > 0 && anyone, staleTime: 30_000,
    queryFn: () => post<Seen[]>("/assessment-templates/seen", { question_ids: questionIds, ...audience }),
  });
}
