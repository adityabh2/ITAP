/** Recruitment types and the small pure helpers the screens share. */
/** Every recruitment screen reads under this key, so one change refreshes them all. */
export const RECRUITMENT_KEYS = [["recruitment"]];
export const STAGES = ["applied", "invited", "assessment_pending", "in_progress", "submitted", "evaluated", "shortlisted", "rejected", "interview", "hired", "closed"] as const;
export const STAGE_LABELS: Record<string, string> = {
  applied: "Applied", invited: "Invited", assessment_pending: "Assessment pending", in_progress: "Assessment in progress",
  submitted: "Submitted", evaluated: "Evaluated", shortlisted: "Shortlisted", rejected: "Rejected", interview: "Interview",
  hired: "Hired", closed: "Closed",
};
export const stageTone = (s: string): "green" | "red" | "amber" | "slate" | "blue" =>
  s === "hired" || s === "shortlisted" ? "green" : s === "rejected" ? "red" : s === "closed" ? "slate" : s === "interview" || s === "evaluated" ? "blue" : "amber";

export type JobSkill = { skill_id: number; skill: string; importance: "required" | "preferred"; weight: number };
export type Job = {
  id: number; title: string; status: "draft" | "open" | "closed"; department_id: number | null; department: string | null;
  designation_id: number | null; designation: string | null; description: string | null; location: string | null;
  experience: string | null; employment_type: string | null; openings: number; closes_on: string | null;
  hiring_manager_id: number | null; hiring_manager: string | null; skills: JobSkill[]; applications: number;
  stages: Record<string, number>;
};
export type Application = {
  id: number; candidate_id: number; candidate: string; email: string; phone: string | null; experience: string | null;
  job_id: number; job: string; stage: string; next_stages: string[]; applied_at: string | null;
  has_assessment: boolean; assessment_status: string | null;
};
export type SkillScore = { skill: string; percent: number | null };
export type Result = {
  score: number; max_score: number; percentage: number; passed: boolean; correct: number; wrong: number; unanswered: number; skills: SkillScore[];
};
export type JobResults = {
  job: string;
  candidates: { application_id: number; candidate: string; email: string; stage: string; percentage: number | null; skills: SkillScore[] }[];
};
export type CreatedAssessment = {
  assessment_id: number; instance_id: number; candidates: number; questions: number;
  skipped: { candidate: string; reason: string }[]; blueprint: { skill: string; count: number }[];
};
export type ApplicationDetail = Application & {
  result: Result | null;
  history: { from_stage: string | null; to_stage: string; actor: string | null; note: string | null; at: string }[];
  reviews: { id: number; reviewer: string | null; recommendation: string | null; comment: string | null; at: string | null }[];
};
export type Dashboard = {
  jobs: number; open_jobs: number; candidates: number; applications: number; stages: Record<string, number>;
  by_job: { job_id: number; job: string; applications: number }[];
};

/**
 * Candidates typed or pasted one per line: "Name, email" or "Name, email, phone" (a header line is skipped).
 * Returns the rows that can be sent and the lines that could not be read.
 */
export function parseCandidates(text: string): { rows: { full_name: string; email: string; phone?: string }[]; bad: string[] } {
  const rows: { full_name: string; email: string; phone?: string }[] = [];
  const bad: string[] = [];
  const seen = new Set<string>();
  for (const raw of text.split(/\r?\n/)) {
    const line = raw.trim();
    if (!line) continue;
    const parts = line.split(/[,;\t]/).map((x) => x.trim()).filter(Boolean);
    const email = parts.find((x) => /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(x));
    if (!email) { if (!/e-?mail/i.test(line)) bad.push(line); continue; }
    const rest = parts.filter((x) => x !== email);
    const name = rest[0] || email.split("@")[0];
    const key = email.toLowerCase();
    if (seen.has(key)) continue;
    seen.add(key);
    rows.push({ full_name: name, email, ...(rest[1] ? { phone: rest[1] } : {}) });
  }
  return { rows, bad };
}
