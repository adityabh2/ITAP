/** Employee enrollment: what each step needs before the next one opens. The server checks all of it again. */
export type Known = { full_name: string | null; department_id: number | null; designation_id: number | null };
export type Named = { id: number; name: string };
export type EnrollProfile = {
  email: string; employee_code: string; on_roster: boolean; email_verified: boolean; resume: boolean; known: Known;
  departments: Named[]; designations: Named[]; skills: string[]; topics: { name: string; level?: number | null; years?: number | null; note?: string | null }[];
};
export type Role = { full_name: string; department: string; designation: string; new_designation: string };
export const STEPS = ["Employee code", "Work e-mail", "Your role", "Your skills", "Review"] as const;
/** Value of the designation list that opens the "mine is missing" field. */
export const MISSING = "missing";

export function startProblem(f: { code: string; email: string; org: string }, needsOrg: boolean): Partial<Record<"code" | "email" | "org", string>> {
  const p: Partial<Record<"code" | "email" | "org", string>> = {};
  if (!f.code.trim()) p.code = "Enter your employee code";
  if (!/^\S+@\S+\.\S+$/.test(f.email.trim())) p.email = "Enter your work e-mail";
  if (needsOrg && !f.org.trim()) p.org = "Enter the organisation code";
  return p;
}

export function roleProblem(r: Role, p: Pick<EnrollProfile, "departments" | "designations" | "known">): Partial<Role> {
  const out: Partial<Role> = {};
  if (r.full_name.trim().length < 2) out.full_name = "Enter your full name";
  if (!r.department && p.departments.length) out.department = "Choose your department";
  if (r.designation === MISSING ? r.new_designation.trim().length < 2 : !r.designation && p.designations.length) out.designation = r.designation === MISSING ? "Write your designation" : "Choose your designation";
  return out;
}

/** Skills to offer while typing: those that start with the text first, never one that is already chosen. */
export function offer(all: string[], chosen: string[], text: string, max = 12): string[] {
  const t = text.trim().toLowerCase(), taken = new Set(chosen.map((c) => c.toLowerCase()));
  const free = all.filter((s) => !taken.has(s.toLowerCase()));
  if (!t) return free.slice(0, max);
  const starts = free.filter((s) => s.toLowerCase().startsWith(t));
  return [...starts, ...free.filter((s) => !s.toLowerCase().startsWith(t) && s.toLowerCase().includes(t))].slice(0, max);
}
