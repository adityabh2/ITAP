/** Shapes and small rules of People & Onboarding. The server decides every stage; this file only words and orders them. */
import type { Tone } from "@/components/ui";

export type Problem = { field: string; kind: "missing" | "duplicate"; message: string; user_id?: number; record_id?: number };
export type ResumeSkill = {
  id: number; name: string; skill_id: number | null; skill: string | null; source: "explicit" | "inferred" | "added"; level: number | null;
  confidence: "high" | "medium" | "low" | null; status: "pending" | "approved" | "rejected"; reviewed_by: string | null; needs_check: boolean;
  evidence?: string | null; context?: string | null; suggestion: { skill_id: number; name: string } | null;
};
export type ResumeData = {
  full_name?: string | null; email?: string | null; phone?: string | null; location?: string | null; experience_years?: number | null;
  jobs?: { title?: string | null; organisation?: string | null; period?: string | null; responsibilities?: string[] }[];
  projects?: unknown[]; education?: unknown[]; certifications?: unknown[];
};
export type ResumeFile = {
  id: number; filename: string; size: number; status: "queued" | "processing" | "ready" | "failed"; error: string | null; method: string | null;
  uploaded_at: string | null; processed_at: string | null; data?: ResumeData | null; skills?: ResumeSkill[];
};
export type OnboardingRecord = {
  id: number; full_name: string | null; email: string | null; employee_code: string | null; phone: string | null;
  department_id: number | null; department: string | null; designation_id: number | null; designation: string | null;
  manager_id: number | null; manager: string | null; joining_date: string | null;
  stage: string; stage_label: string; status: string; error: string | null; note: string | null; user_id: number | null;
  created_at: string; created_by: string | null; submitted_by: string | null; approved_by: string | null; approved_at: string | null; activated_at: string | null;
  problems: Problem[]; skills: { approved: number; pending: number; rejected: number; unmatched: number };
  resume: ResumeFile | null;
  invitation: { status: string; sent_at: string | null; attempts: number; error: string | null } | null;
  can_send_email?: boolean;
};
export type Counts = { [k in "all" | "review" | "approval" | "processing" | "creating" | "failed" | "invited" | "complete" | "rejected"]: number } & { stages?: Record<string, number> };
export type Summary = {
  counts: Counts; incomplete: number; unmatched_skills: number; can_send_email: boolean; in_progress: number; funnel: { step: string; people: number }[];
};
export type UploadResult = { filename: string; result: "uploaded" | "duplicate" | "refused"; message: string | null; record_id?: number | null; resume_id?: number | null };

export const RESUME_TYPES = ".pdf,.docx,.txt";
export const MAX_RESUME_BYTES = 10 * 1024 * 1024;

/** Lists that are shown only while somebody is on them. */
export const QUIET = ["creating", "rejected"];

/** The lists HR works through, in the order the work happens. "" is everyone. */
export const GROUPS: { key: string; label: string; empty: string }[] = [
  { key: "review", label: "To review", empty: "Nobody to review. Upload resumes or add an employee to start." },
  { key: "approval", label: "Pending approval", empty: "Nobody is waiting for approval." },
  { key: "processing", label: "Processing", empty: "No resume is being read right now." },
  { key: "creating", label: "Creating accounts", empty: "No account is being created right now." },
  { key: "failed", label: "Failed", empty: "Nothing has failed." },
  { key: "invited", label: "Invited", empty: "No open invitations." },
  { key: "complete", label: "Completed", empty: "Nobody has finished onboarding yet." },
  { key: "rejected", label: "Rejected", empty: "Nobody was rejected." },
  { key: "", label: "All records", empty: "No onboarding records yet. Upload resumes or add an employee to start." },
];

const TONES: Record<string, Tone> = {
  draft: "slate", uploaded: "blue", processing: "blue", failed: "red", review: "amber", pending_approval: "amber", approved: "blue", account_failed: "red",
  account_created: "blue", invited: "blue", invite_failed: "red", active: "green", complete: "green", inactive: "slate", rejected: "slate",
};
export const stageTone = (stage: string): Tone => TONES[stage] ?? "slate";

export const isEditable = (r: Pick<OnboardingRecord, "status">) => ["draft", "failed", "review"].includes(r.status);
export const isBusy = (r: Pick<OnboardingRecord, "stage">) => ["uploaded", "processing", "approved"].includes(r.stage);

/** The one thing to do next for this person, in words. */
export function nextStep(r: OnboardingRecord): string {
  switch (r.stage) {
    case "uploaded": case "processing": return "The resume is being read";
    case "failed": return "Read the resume again, or fill in the details by hand";
    case "draft": case "review": return r.problems.length ? r.problems[0].message : r.skills.pending ? `Check ${r.skills.pending} ${r.skills.pending === 1 ? "skill" : "skills"}, then send for approval` : "Send for approval";
    case "pending_approval": return "Approve, send back or reject";
    case "approved": return "The account is being created";
    case "account_failed": return r.error ?? "Create the account again";
    case "account_created": return r.can_send_email === false ? "Set up the mail server so the invitation can be sent" : r.invitation?.error ? `The first try failed; it is sent again shortly. ${r.invitation.error}` : "The invitation is about to be sent";
    case "invite_failed": return r.invitation?.error ?? "Send the invitation again";
    case "invited": return "Waiting for the first sign-in";
    case "active": return "Signed in; still finishing the first steps";
    default: return "";
  }
}

export const STEPS = ["Resume", "Review", "Approval", "Account", "Invitation", "Signed in"];
/** How far along STEPS a record is: the index of the step it is at, or STEPS.length when finished. */
export function stepIndex(stage: string): number {
  return ({ draft: 1, uploaded: 0, processing: 0, failed: 0, review: 1, pending_approval: 2, approved: 3, account_failed: 3, account_created: 4,
    invited: 5, invite_failed: 4, active: 5, complete: 6, inactive: 6, rejected: 2 } as Record<string, number>)[stage] ?? 0;
}

export const CONFIDENCE: Record<string, { label: string; tone: Tone }> = {
  high: { label: "Strong evidence", tone: "green" }, medium: { label: "Some evidence", tone: "blue" }, low: { label: "Only mentioned", tone: "amber" },
};
export const SOURCE: Record<string, string> = { explicit: "Written in the resume", inferred: "Worked out from the text", added: "Added by HR" };
export const LEVELS = ["Beginner", "Intermediate", "Advanced"];

/** One readable line for a project, course or certificate, whatever fields the reader found. */
export function lineOf(v: unknown): string {
  if (typeof v === "string") return v;
  if (v && typeof v === "object") return Object.values(v as Record<string, unknown>).filter((x) => typeof x === "string" || typeof x === "number").join(" · ");
  return "";
}

/** Why a file cannot be uploaded, before it is sent. The server checks again. */
export function fileProblem(f: { name: string; size: number }): string | null {
  if (!/\.(pdf|docx|txt)$/i.test(f.name)) return "Only PDF, DOCX and TXT resumes can be uploaded";
  if (f.size > MAX_RESUME_BYTES) return "A resume can be at most 10 MB";
  if (f.size === 0) return "This file is empty";
  return null;
}
