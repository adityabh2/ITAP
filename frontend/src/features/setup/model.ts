/**
 * Pure helpers for the organisation setup wizard, the dashboard setup checklist, the organisation structure view and
 * the people list. No React, no fetching: everything here is unit-tested (model.test.ts).
 */

export type SetupStatus = {
  organization: { name: string | null; timezone: string | null; setup_completed_at: string | null };
  counts: Record<string, number>;
  departments_without_head: { id: number; name: string }[];
  email_configured?: boolean;
  roles: { code: string; name: string; count: number }[];
  steps: Record<string, boolean>;
  complete: number;
  total: number;
  warnings: { step: string; message: string }[];
};

// ---------------------------------------------------------------- dashboard checklist

export type ChecklistItem = { key: string; label: string; done: boolean; detail: string; to: string };

/** Setup checklist for the admin dashboard, derived from GET /organization/setup-status. The setup items all
 * point to the one quick-setup page; skills and assessments point to where they are created. */
export function checklistItems(s: SetupStatus): ChecklistItem[] {
  const c = s.counts;
  const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
  return [
    { key: "profile", label: "Name your organisation", done: !!s.steps.profile, detail: s.organization.name ?? "", to: "/admin/setup" },
    { key: "departments", label: "Add departments", done: c.departments > 0, detail: plural(c.departments, "department"), to: "/admin/setup" },
    { key: "people", label: "Add people", done: c.employees > 1, detail: plural(c.employees, "person", "people"), to: "/admin/setup" },
    { key: "heads", label: "Pick department heads", done: c.departments > 0 && !s.departments_without_head.length,
      detail: s.departments_without_head.length ? `${s.departments_without_head.length} without a head` : plural(c.heads, "head"), to: "/admin/setup" },
    { key: "skills", label: "Build the skills library", done: c.skills > 0, detail: plural(c.skills, "skill"), to: "/admin/growth/skills" },
    { key: "assessments", label: "Create a first examination", done: c.assessments > 0, detail: plural(c.assessments, "assessment"), to: "/admin/assess/create" },
  ];
}

/** Show the checklist while any of the basics is still missing. */
export function needsSetup(s: SetupStatus | null | undefined) {
  if (!s) return false;
  return checklistItems(s).some((i) => !i.done);
}

/** "Empty" organisation: nothing to chart yet, so the dashboard shows only the checklist. */
export function isEmptyOrganisation(s: SetupStatus | null | undefined) {
  return !!s && s.counts.departments === 0 && s.counts.employees <= 1;
}

// ---------------------------------------------------------------- hierarchy

export type DeptLike = { id: number; name: string; parent_id?: number | null };
export type TreeNode<T> = T & { depth: number; children: TreeNode<T>[] };

/**
 * Nest departments by `parent_id`. A department whose parent is missing (inactive, out of scope) becomes a root;
 * a loop in old data is broken instead of recursing forever. Siblings are sorted by name.
 */
export function buildDeptTree<T extends DeptLike>(items: T[]): TreeNode<T>[] {
  const byId = new Map(items.map((d) => [d.id, d]));
  const kids = new Map<number | null, T[]>();
  for (const d of items) {
    const parent = d.parent_id != null && byId.has(d.parent_id) && d.parent_id !== d.id ? d.parent_id : null;
    kids.set(parent, [...(kids.get(parent) ?? []), d]);
  }
  const seen = new Set<number>();
  const build = (parent: number | null, depth: number): TreeNode<T>[] =>
    (kids.get(parent) ?? [])
      .filter((d) => !seen.has(d.id))
      .sort((a, b) => a.name.localeCompare(b.name))
      .map((d) => {
        seen.add(d.id);
        return { ...d, depth, children: build(d.id, depth + 1) };
      });
  const roots = build(null, 0);
  // Anything not reached sits on a loop: show it as a root rather than hide it.
  for (const d of items) if (!seen.has(d.id)) { seen.add(d.id); roots.push({ ...d, depth: 0, children: build(d.id, 1) }); }
  return roots;
}

/** Depth-first flattening (for indented lists and selects). */
export function flattenTree<T>(nodes: TreeNode<T>[]): TreeNode<T>[] {
  return nodes.flatMap((n) => [n, ...flattenTree(n.children)]);
}

/** Ids of a department and all of its descendants (a department cannot be moved under one of these). */
export function descendantIds(items: DeptLike[], id: number): Set<number> {
  const out = new Set<number>([id]);
  let grew = true;
  while (grew) {
    grew = false;
    for (const d of items) if (d.parent_id != null && out.has(d.parent_id) && !out.has(d.id)) { out.add(d.id); grew = true; }
  }
  return out;
}

/** Group a department's people by designation; linked designations without people are listed with 0. */
export function designationGroups<M extends { designation_id: number | null; designation: string | null }>(members: M[], linked: { id: number; name: string }[]) {
  const groups = new Map<string, { key: string; name: string; people: M[] }>();
  for (const d of linked) groups.set(String(d.id), { key: String(d.id), name: d.name, people: [] });
  for (const m of members) {
    const key = m.designation_id ? String(m.designation_id) : "none";
    if (!groups.has(key)) groups.set(key, { key, name: m.designation ?? "No designation", people: [] });
    groups.get(key)!.people.push(m);
  }
  return [...groups.values()].sort((a, b) => (a.key === "none" ? 1 : b.key === "none" ? -1 : a.name.localeCompare(b.name)));
}

// ---------------------------------------------------------------- people

export const ACCOUNT_STATES: Record<string, { label: string; tone: "green" | "amber" | "slate" | "red" | "blue" }> = {
  active: { label: "Active", tone: "green" },
  invited: { label: "Pending activation, invited", tone: "amber" },
  pending_activation: { label: "Pending activation", tone: "amber" },
  deactivated: { label: "Inactive", tone: "slate" },
  pending_verification: { label: "Pending verification", tone: "amber" },
  pending_approval: { label: "Pending approval", tone: "amber" },
  rejected: { label: "Rejected", tone: "red" },
};

/** Account state shown in the people list (the API sends `account_state`; older payloads only `status`). */
export function accountState(e: { status: string; account_state?: string | null }) {
  const key = e.account_state ?? (e.status === "inactive" ? "deactivated" : e.status);
  return { key, ...(ACCOUNT_STATES[key] ?? { label: key.replace(/_/g, " "), tone: "slate" as const }) };
}

export const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

// ---------------------------------------------------------------- roles

/** Turn a 409 from POST /employees into a short message on the right field. */
export function duplicateField(message: string): { field: "email" | "employee_code" | null; text: string } {
  const m = message.toLowerCase();
  if (m.includes("e-mail") || m.includes("invited")) return { field: "email", text: m.includes("invited") ? "Already invited" : "E-mail already registered" };
  if (m.includes("employee id") || m.includes("employee code")) return { field: "employee_code", text: "Code already in use" };
  return { field: null, text: message };
}

/** Single-role picker for the add-person row: Employee first, then the usual management roles. */
const ROLE_ORDER = ["employee", "team_lead", "department_head", "org_admin", "exam_reviewer", "assessment_manager", "performance_reviewer", "super_admin"];
export function roleChoices(options: { code: string; name: string }[], who: { canAssign: boolean; isSuper: boolean }) {
  const rank = (c: string) => (ROLE_ORDER.indexOf(c) + 1 || 99);
  return [...options].sort((a, b) => rank(a.code) - rank(b.code)).map((r) => ({
    code: r.code, label: r.name,
    disabled: r.code !== "employee" && (!who.canAssign || (r.code === "super_admin" && !who.isSuper)),
  }));
}

// ---------------------------------------------------------------- import

export const IMPORT_COLUMNS: [string, string][] = [
  ["full_name", "Required."],
  ["email", "Required. Work e-mail; must not already have an account."],
  ["employee_code", "Optional. Must be unique."],
  ["department", "Optional. Existing department name or code (case-insensitive)."],
  ["designation", "Optional. Existing designation name or code."],
  ["manager_email", "Optional. An existing user, or another row in the same file."],
  ["joining_date", "Optional. YYYY-MM-DD."],
  ["roles", "Optional. Role codes or names separated by semicolons (e.g. employee;team_lead). Defaults to employee."],
];

export type ImportRow = { row: number; full_name: string; email: string; status: "ready" | "invalid" | "created" | "failed"; errors: string[] } & Record<string, any>;

export function importSummary(rows: ImportRow[]) {
  const by = (s: ImportRow["status"]) => rows.filter((r) => r.status === s).length;
  return { total: rows.length, ready: by("ready"), invalid: by("invalid"), created: by("created"), failed: by("failed") };
}
