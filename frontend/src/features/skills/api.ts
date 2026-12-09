/** Skill matrix and skill history for one employee. */
import { get, qs } from "@/services/api-client";

export type MatrixRow = {
  skill_id: number; skill: string; required_level: number | null; required_source: string | null; current_level: number | null;
  self_rating: number | null; manager_rating: number | null; gap: number; assessment_indicator: number | null;
  assessment_evidence_count: number; assessment_average: number | null; verified_work_count: number;
  verified_work_quality: number | null; trend: "up" | "down" | "flat" | null;
  target_proficiency: number | null; difficulty: string | null; previous_level: number | null; improvement_pct: number | null;
  last_assessment_date: string | null; next_reassessment_date: string | null; reassessment_due: boolean;
  reassessment_interval_days: number;
  recommended_modules: { module_id: number; name: string; assigned: boolean; gap: number }[];
};

export type HistoryPoint = { at: string; kind: "official" | "assessment"; level: number | null; previous_level: number | null; score: number | null };
export type SkillSeries = {
  skill_id: number; skill: string; current_level: number | null; required_level: number | null; target_proficiency: number | null;
  previous_level: number | null; improvement_pct: number | null; points: HistoryPoint[];
};
export type StrengthRow = { skill_id: number; skill: string; current_level: number | null; required_level: number | null; gap: number; margin: number; assessment_average: number | null };
export type SkillHistory = { user_id: number; skills: SkillSeries[]; strongest: StrengthRow[]; weakest: StrengthRow[] };

export const skillsApi = {
  matrix: (uid: number) => get<MatrixRow[]>(`/employees/${uid}/skills`),
  history: (uid: number, skillId?: number) => get<SkillHistory>(`/employees/${uid}/skills/history${qs({ skill_id: skillId })}`),
};
