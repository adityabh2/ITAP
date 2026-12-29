import type { ResumeFile } from "@/features/onboarding/model";
/** Recruitment types and the small pure helpers the screens share. */
/** Every recruitment screen reads under this key, so one change refreshes them all. */
export const RECRUITMENT_KEYS = [["recruitment"]];
export const STAGES = ["applied", "invited", "assessment_pending", "in_progress", "submitted", "evaluated", "shortlisted", "rejected", "interview", "hired", "withdrawn", "closed"] as const;
export const STAGE_LABELS: Record<string, string> = {
  applied: "Applied", invited: "Invited", assessment_pending: "Assessment pending", in_progress: "Assessment in progress",
  submitted: "Submitted", evaluated: "Evaluated", shortlisted: "Shortlisted", rejected: "Rejected", interview: "Interview",
  hired: "Hired", withdrawn: "Withdrawn", closed: "Closed",
};
/** The pipeline board: neighbouring exam stages share a column. Every stage is in exactly one. */
export const PIPELINE = [
  { label: "Applied", stages: ["applied"] }, { label: "Invited", stages: ["invited", "assessment_pending"] },
  { label: "In progress", stages: ["in_progress"] }, { label: "Submitted", stages: ["submitted"] }, { label: "Evaluated", stages: ["evaluated"] },
  { label: "Shortlisted", stages: ["shortlisted"] }, { label: "Interview", stages: ["interview"] }, { label: "Hired", stages: ["hired"] },
  { label: "Left", stages: ["rejected", "withdrawn", "closed"] },
] as const;
/** Which column of the pipeline a stage belongs to. */
export const stepOf = (stage: string) => PIPELINE.findIndex((p) => (p.stages as readonly string[]).includes(stage));
/** Stages in the order of the process, the ones that end it last. */
export const inOrder = (stages: string[]) => [...stages].sort((x, y) => stepOf(x) - stepOf(y));
/** The stage filter: every step, and the single stages of a step that joins several. */
export const STAGE_CHOICES: { value: string; label: string }[] = PIPELINE.flatMap((p) => (p.stages.length === 1 ? [{ value: p.stages[0] as string, label: p.label as string }]
  : [{ value: p.stages.join(","), label: `${p.label} (all)` }, ...p.stages.map((s) => ({ value: s as string, label: STAGE_LABELS[s] }))]));
export const initials = (n: string | null) => (n ?? "?").trim().split(/\s+/).map((w) => w[0]).slice(0, 2).join("").toUpperCase();
export function pipelineCounts(jobs: { stages: Record<string, number> }[]): Record<string, number> {
  return Object.fromEntries(PIPELINE.map((c) => [c.label, jobs.reduce((n, j) => n + c.stages.reduce((m, s) => m + (j.stages[s] ?? 0), 0), 0)]));
}

/** How a candidate's sign-in details travelled. "Sent" means the mail server accepted the message, not that it was read. */
export const ACCESS_LABELS: Record<string, string> = {
  queued: "Queued", retrying: "Retrying", sent: "Sent", resent: "Sent again", failed: "Failed", cancelled: "Cancelled",
  revoked: "Revoked", not_set_up: "Not e-mailed", used: "Signed in", expired: "Expired",
};
export const accessTone = (s: string): "green" | "red" | "amber" | "slate" | "blue" =>
  s === "used" ? "green" : s === "sent" || s === "resent" ? "blue" : s === "failed" || s === "expired" ? "red" : s === "queued" ? "blue" : s === "retrying" || s === "not_set_up" ? "amber" : "slate";
export const PROGRESS_LABELS: Record<string, string> = {
  pending: "Not started", in_progress: "In progress", submitted: "Submitted", evaluated: "Evaluated", missed: "Missed",
};
export type Credential = {
  application_id: number; candidate: string; email: string; username: string; closes_at: string; emailed: boolean;
  method?: AccessMethod; expires_at?: string;
  /** Only when nothing could be e-mailed: otherwise nobody but the candidate ever sees them. */
  password?: string; login_url?: string;
};
export type AccessMethod = "password" | "code" | "link";
export type AccessPolicy = { method: AccessMethod; valid_hours: number | null };
export const METHODS: { key: AccessMethod; label: string; hint: string }[] = [
  { key: "password", label: "Temporary password", hint: "They type their e-mail address and a 14-character password." },
  { key: "code", label: "Access code", hint: "They type their e-mail address and a short code like K7M2P-9QXRT." },
  { key: "link", label: "Personal link", hint: "They open the link in the e-mail and press one button. Whoever has the link can use it." },
];
/** The two halves of a personal link's address after the #, or null for an ordinary visit. */
export function linkParts(hash: string): { username: string; password: string } | null {
  const m = /^#(TV-CND-[A-Z0-9]{4,20})\.([^\s.]{8,60})$/i.exec(hash);
  return m ? { username: m[1], password: m[2] } : null;
}
export const credentialText = (c: Credential) => (c.method === "link" ? `Open once to take the examination: ${c.login_url}` : `Sign in: ${c.login_url}\nE-mail: ${c.email}\n${c.method === "code" ? "Access code" : "One-time password"}: ${c.password}`);
export type RecruitmentExam = {
  instance_id: number; name: string; job_id: number; job: string; opens_at: string; closes_at: string; mode: string; duration_minutes: number | null;
  state: "open" | "upcoming" | "closed"; candidates: number; progress: Record<string, number>; access: Record<string, number>; average: number | null;
};
export const stageTone = (s: string): "green" | "red" | "amber" | "slate" | "blue" =>
  s === "hired" || s === "shortlisted" ? "green" : s === "rejected" ? "red" : s === "closed" || s === "withdrawn" ? "slate" : s === "interview" || s === "evaluated" ? "blue" : "amber";

export type JobSkill = { skill_id: number; skill: string; importance: "required" | "preferred"; weight: number };
export type Job = {
  id: number; title: string; status: "draft" | "open" | "closed" | "archived"; department_id: number | null; department: string | null;
  designation_id: number | null; designation: string | null; description: string | null; location: string | null;
  experience: string | null; employment_type: string | null; openings: number; closes_on: string | null;
  hiring_manager_id: number | null; hiring_manager: string | null; skills: JobSkill[]; applications: number;
  stages: Record<string, number>;
};
export const JOB_STATUS = { open: { label: "Open", tone: "green" }, draft: { label: "Draft", tone: "amber" }, closed: { label: "Closed", tone: "slate" }, archived: { label: "Archived", tone: "slate" } } as const;
/** Candidates and assessments can only be added while a job is open or being prepared. */
export const takesPeople = (j: Pick<Job, "status">) => j.status === "open" || j.status === "draft";
export const RECOMMENDATION: Record<string, string> = { hire: "Hire", hold: "Hold", reject: "Reject" };
export const ABOUT: Record<string, string> = { exam: "after the exam", interview: "after the interview" };
/** Who wrote it, when in the process, and what they recommend: the start of a remark in a table. */
export const remarkFrom = (r: { reviewer: string | null; about?: string | null; recommendation: string | null }) =>
  `${r.reviewer ?? "Reviewer"}${r.about ? `, ${ABOUT[r.about]}` : ""}${r.recommendation ? ` (${RECOMMENDATION[r.recommendation] ?? r.recommendation})` : ""}`;
export type Application = {
  id: number; candidate_id: number; candidate: string; email: string; phone: string | null; experience: string | null;
  job_id: number; job: string; stage: string; next_stages: string[]; applied_at: string | null;
  has_assessment: boolean; assessment_status: string | null; instance_id: number | null; access_status: string | null;
  access?: { status: string; mail: string | null; mail_error: string | null; issued_at: string | null; expires_at: string | null; used_at: string | null; revoked_at: string | null } | null;
};
/** A sign-in that still opens the examination, or a session that came from one. */
export const canRevoke = (a: Application) => a.has_assessment && !!a.access_status && a.access_status !== "revoked" && !["submitted", "evaluated", "missed"].includes(a.assessment_status ?? "");
/** New sign-in details make sense while the candidate is in the process and has not finished. */
export const canReissue = (a: Application) => a.has_assessment && a.next_stages.length > 0 && !["submitted", "evaluated", "missed"].includes(a.assessment_status ?? "");
/** Each skill's share of the paper, in whole percent, from the weights. */
export function shares(weights: Record<number, number>, ids: number[]): Record<number, number> {
  const total = ids.reduce((n, i) => n + (weights[i] || 1), 0);
  return Object.fromEntries(ids.map((i) => [i, Math.round(((weights[i] || 1) / total) * 100)]));
}
export type CheckedRow = { full_name: string; email: string; status: "new" | "known" | "on_job" | "employee" | "invalid" | "repeated"; note: string | null };
export type SkillScore = { skill: string; percent: number | null };
export type Result = {
  score: number; max_score: number; percentage: number; passed: boolean; correct: number; wrong: number; unanswered: number; skills: SkillScore[];
};
export type JobResults = {
  job: string;
  candidates: { application_id: number; candidate: string; email: string; stage: string; next_stages: string[]; percentage: number | null; skills: SkillScore[];
    /** People's average rating (1 to 5) per skill, kept apart from the marks. */
    ratings: Record<string, number>; interview: { title: string; status: string; outcome: string | null } | null;
    reviews: { reviewer: string | null; recommendation: string | null; comment: string | null; about?: "exam" | "interview" | null }[] }[];
};
export type PreviewPerson = { application_id: number; candidate: string; email: string; reason: string };
/** What creating the assessment would do. Asking for it saves and sends nothing. */
export type AssessmentPreview = {
  job: string; questions: number; marks: number; duration_minutes: number; opens_at: string; closes_at: string; mode: string; unique_papers: boolean;
  skills: { skill_id: number; skill: string; weight: number; count: number; difficulty: Record<string, number>; any_difficulty: number }[];
  eligible: PreviewPerson[]; invited: PreviewPerson[]; assessed: PreviewPerson[]; excluded: PreviewPerson[]; invalid: PreviewPerson[];
  ok: boolean; shortage: { skill_id: number; skill: string; need: number; have: number; missing: number }[]; message: string | null;
  email_ready: boolean; background: boolean;
  sample: { title: string; scenario: string | null; skill: string; difficulty: string; marks: number; options: string[] }[];
};
export type CreatedAssessment = {
  /** "queued": the server is still making it; follow the campaign. */
  campaign_id: number; status: "queued" | "done"; assessment_id?: number; instance_id?: number; candidates: number; questions: number;
  skipped: { candidate: string; reason: string }[]; blueprint: { skill: string; count: number }[];
  /** Only when nothing could be e-mailed; shown once. */
  credentials?: Credential[];
};
export type ScoreRow = {
  skill_id: number; skill: string; importance: string; exam_percent: number | null; average_rating: number | null;
  ratings: { reviewer_id: number | null; reviewer: string | null; rating: number; comment: string | null; evidence: string | null }[];
};
export type Interview = {
  id: number; title: string; scheduled_at: string | null; location: string | null; status: string; outcome: string | null; notes: string | null };
export const INTERVIEW_STATUS: Record<string, string> = { scheduled: "Scheduled", completed: "Completed", cancelled: "Cancelled", no_show: "Did not attend" };
export const INTERVIEW_OUTCOME: Record<string, string> = { passed: "Passed", on_hold: "On hold", failed: "Not passed" };
export type ReportRow = {
  job_id: number; job: string; status: string; openings: number; applications: number; invited: number; completed: number; average: number | null;
  shortlisted: number; interview: number; hired: number; rejected: number };
export type Wanted = { skill: string; found: boolean; inferred: boolean; evidence: string | null; context: string | null };
export type JobResume = ResumeFile & {
  job_id: number; candidate_id: number | null; name: string | null; email: string | null; phone: string | null; experience_years: number | null; application_id: number | null;
  stage: string | null; needs_details: boolean;
  /** confirmed: a candidate already. found: one address was read. several / missing: somebody has to choose or type it. null: still being read. */
  email_status: "confirmed" | "found" | "several" | "missing" | null; emails: string[]; editable: boolean; known_candidate: string | null; match: { percent: number | null; calculation: string; required: Wanted[]; preferred: Wanted[]; experience?: { asked: string; years: number | null; met: boolean | null } | null } | null;
};
export type ApplicationDetail = Application & {
  result: Result | null;
  employee_record?: number | null;
  resume?: JobResume | null;
  history: { from_stage: string | null; to_stage: string; actor: string | null; note: string | null; at: string }[];
  scorecard: ScoreRow[]; interviews: Interview[];
  reviews: { id: number; reviewer: string | null; recommendation: string | null; comment: string | null; at: string | null; about?: "exam" | "interview" | null; interview_id?: number | null }[];
};
export type Dashboard = {
  new_applications: number; interviews_scheduled: number; invitations: Record<string, number>;
  jobs: number; open_jobs: number; candidates: number; applications: number; stages: Record<string, number>;
  by_job: { job_id: number; job: string; applications: number }[];
  resumes: { reading: number; details: number; confirm: number; review: number; ready: number; all: number };
  emails?: Record<"confirmed" | "found" | "several" | "missing", number>;
  weeks: { start: string; label: string; applied: number; assessed: number }[];
  assessments: { published: number; open: number; upcoming: number };
};

/**
 * Candidates typed or pasted one per line: "Name, email" or "Name, email, phone" (a header line is skipped).
 * Returns the rows that can be sent and, for each line that cannot, its number and what is wrong with it.
 */
export type RowProblem = { line: number; text: string; reason: string };
export const CSV_TEMPLATE = [{ Name: "Asha Rao", "E-mail": "asha@example.org", Phone: "555-0101" }];
export function parseCandidates(text: string): { rows: { full_name: string; email: string; phone?: string }[]; bad: RowProblem[] } {
  const rows: { full_name: string; email: string; phone?: string }[] = [];
  const bad: RowProblem[] = [];
  const seen = new Set<string>();
  for (const [i, raw] of text.split(/\r?\n/).entries()) {
    const line = raw.replace(/^\uFEFF/, "").trim();
    if (!line) continue;
    const parts = splitCells(line).filter(Boolean);
    const email = parts.find((x) => /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(x));
    if (!email) {
      if (!/e-?mail/i.test(line)) bad.push({ line: i + 1, text: line, reason: line.includes("@") ? "The e-mail address is not valid" : "No e-mail address" });
      continue;
    }
    const rest = parts.filter((x) => x !== email);
    const name = rest[0] || email.split("@")[0];
    const key = email.toLowerCase();
    if (seen.has(key)) { bad.push({ line: i + 1, text: line, reason: "Same e-mail as an earlier line" }); continue; }
    seen.add(key);
    rows.push({ full_name: name, email, ...(rest[1] ? { phone: rest[1] } : {}) });
  }
  return { rows, bad };
}

/** One line of a CSV file (or of rows pasted from a spreadsheet): quoted cells may contain the separator. */
function splitCells(line: string): string[] {
  const out: string[] = [];
  let cell = "", quoted = false;
  for (let i = 0; i < line.length; i++) {
    const c = line[i];
    if (quoted) {
      if (c === '"' && line[i + 1] === '"') { cell += '"'; i++; }
      else if (c === '"') quoted = false;
      else cell += c;
    } else if (c === '"' && !cell.trim()) { quoted = true; cell = ""; }
    else if (c === "," || c === ";" || c === "\t") { out.push(cell.trim()); cell = ""; }
    else cell += c;
  }
  out.push(cell.trim());
  return out;
}

/** What a resume needs from a person now. */
/** The same three bands the resume analysis counts. */
export const matchBand = (percent: number | null): "strong" | "partial" | "low" | null => (percent == null ? null : percent >= 75 ? "strong" : percent >= 40 ? "partial" : "low");
export const isReading = (r: { status: string }) => ["queued", "processing"].includes(r.status);

export function resumeStep(r: Pick<JobResume, "status" | "email_status" | "name" | "error" | "known_candidate"> & { skills_to_check?: number }): { label: string; tone: "green" | "amber" | "blue" | "slate" | "red"; can: "confirm" | "fix" | null } {
  if (["queued", "processing"].includes(r.status)) return { label: "Being read", tone: "slate", can: null };
  if (r.email_status === "confirmed") return r.skills_to_check ? { label: `${r.skills_to_check} skills to check`, tone: "blue", can: null } : { label: "Added", tone: "green", can: null };
  if (r.status === "failed") return { label: "Could not be read", tone: "red", can: "fix" };
  if (r.email_status === "missing") return { label: "E-mail required", tone: "red", can: "fix" };
  if (r.email_status === "several") return { label: "Choose the e-mail", tone: "amber", can: "fix" };
  if (r.error || !r.name) return { label: r.error ? "Needs attention" : "Name required", tone: "amber", can: "fix" };
  return { label: "Ready to confirm", tone: "blue", can: "confirm" };
}

export type SkillCell = { skill: string; resume: boolean | null; evidence: string | null; percent: number | null; rating: number | null };
/** One row per applicant, one cell per skill the job asks for. */
export function skillMatrix(job: Pick<Job, "skills">, people: JobResults["candidates"], resumes: Pick<JobResume, "application_id" | "match">[]): { application_id: number; candidate: string; cells: SkillCell[] }[] {
  const read = new Map(resumes.filter((r) => r.application_id && r.match).map((r) => [r.application_id, new Map([...r.match!.required, ...r.match!.preferred].map((s) => [s.skill, s]))]));
  return people.map((p) => ({ application_id: p.application_id, candidate: p.candidate, cells: job.skills.map((s) => {
    const cv = read.get(p.application_id), hit = cv?.get(s.skill);
    return { skill: s.skill, resume: cv ? !!hit?.found : null, evidence: hit?.evidence ?? null, percent: p.skills.find((x) => x.skill === s.skill)?.percent ?? null, rating: p.ratings[s.skill] ?? null };
  }) }));
}
