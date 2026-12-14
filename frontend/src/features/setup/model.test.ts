import { describe, expect, it } from "vitest";
import {
  accountState, buildDeptTree, checklistItems, descendantIds, flattenTree, importSummary,
  designationGroups, duplicateField, isEmptyOrganisation, needsSetup, roleChoices, type SetupStatus,
} from "./model";

const status = (over: Partial<SetupStatus> = {}, counts: Record<string, number> = {}): SetupStatus => ({
  organization: { name: "Acme", timezone: "Asia/Kolkata", setup_completed_at: null },
  counts: { departments: 0, designations: 0, employees: 1, heads: 0, skills: 0, assessments: 0, ...counts },
  departments_without_head: [],
  roles: [],
  steps: { profile: false, departments: false, designations: false, leadership: false, employees: false, roles: false, review: false },
  complete: 0,
  total: 6,
  warnings: [],
  ...over,
});

describe("dashboard checklist", () => {
  it("derives every item from counts and steps", () => {
    const s = status({ departments_without_head: [{ id: 1, name: "Ops" }] }, { departments: 1, skills: 3 });
    const items = Object.fromEntries(checklistItems(s).map((i) => [i.key, i]));
    expect(items.departments.done).toBe(true);
    expect(items.people.done).toBe(false);
    expect(items.heads.detail).toBe("1 without a head");
    expect(items.heads.done).toBe(false);
    expect(items.departments.to).toBe("/admin/setup");
    expect(items.skills.detail).toBe("3 skills");
    expect(items.assessments.to).toBe("/admin/assess/create");  // the one standard builder
    expect(needsSetup(s)).toBe(true);
    expect(isEmptyOrganisation(s)).toBe(false);
    expect(isEmptyOrganisation(status())).toBe(true);
  });
  it("disappears once everything exists", () => {
    const steps = { profile: true, departments: true, designations: true, leadership: true, employees: true, roles: true, review: false };
    expect(needsSetup(status({ steps }, { departments: 2, designations: 2, employees: 9, heads: 2, skills: 4, assessments: 1 }))).toBe(false);
  });
});

describe("hierarchy", () => {
  const depts = [
    { id: 1, name: "Engineering", parent_id: null },
    { id: 2, name: "Web", parent_id: 1 },
    { id: 3, name: "API", parent_id: 1 },
    { id: 4, name: "Orphan", parent_id: 99 },
    { id: 5, name: "Loop A", parent_id: 6 },
    { id: 6, name: "Loop B", parent_id: 5 },
  ];
  it("nests by parent, sorts siblings and keeps orphans and loops visible", () => {
    const flat = flattenTree(buildDeptTree(depts));
    expect(flat.map((d) => [d.name, d.depth])).toEqual([
      ["Engineering", 0], ["API", 1], ["Web", 1], ["Orphan", 0], ["Loop A", 0], ["Loop B", 1],
    ]);
    expect(flat).toHaveLength(depts.length);
  });
  it("lists a department and its descendants", () => {
    expect([...descendantIds(depts, 1)].sort()).toEqual([1, 2, 3]);
  });
});

describe("people", () => {
  it("maps account states", () => {
    expect(accountState({ status: "invited", account_state: "pending_activation" }).label).toBe("Pending activation");
    expect(accountState({ status: "inactive" }).key).toBe("deactivated");
  });
});

describe("structure", () => {
  it("groups people by designation, keeps empty linked designations and puts unassigned last", () => {
    const g = designationGroups(
      [{ designation_id: 2, designation: "Dev" }, { designation_id: null, designation: null }, { designation_id: 2, designation: "Dev" }],
      [{ id: 2, name: "Dev" }, { id: 3, name: "Architect" }],
    );
    expect(g.map((x) => [x.name, x.people.length])).toEqual([["Architect", 0], ["Dev", 2], ["No designation", 1]]);
  });
});

describe("duplicate messages", () => {
  it("maps backend 409s to a short message on the right field", () => {
    expect(duplicateField("An account with e-mail a@b.co already exists")).toEqual({ field: "email", text: "E-mail already registered" });
    expect(duplicateField("a@b.co has already been invited; resend the invitation")).toEqual({ field: "email", text: "Already invited" });
    expect(duplicateField("Employee ID E-1 is already in use")).toEqual({ field: "employee_code", text: "Code already in use" });
    expect(duplicateField("Something else").field).toBeNull();
  });
});

describe("role picker", () => {
  it("puts Employee first and locks roles the caller cannot grant", () => {
    const opts = [{ code: "super_admin", name: "Super Administrator" }, { code: "team_lead", name: "Manager" }, { code: "employee", name: "Employee" }];
    expect(roleChoices(opts, { canAssign: true, isSuper: false }).map((r) => [r.code, r.disabled])).toEqual([["employee", false], ["team_lead", false], ["super_admin", true]]);
    expect(roleChoices(opts, { canAssign: false, isSuper: false }).filter((r) => !r.disabled).map((r) => r.code)).toEqual(["employee"]);
  });
});

describe("import", () => {
  it("summarises row statuses", () => {
    const rows = [
      { row: 2, full_name: "a", email: "a@x.io", status: "created", errors: [] },
      { row: 3, full_name: "b", email: "b@x.io", status: "invalid", errors: ["bad"] },
      { row: 4, full_name: "c", email: "c@x.io", status: "failed", errors: ["x"] },
    ] as any;
    expect(importSummary(rows)).toEqual({ total: 3, ready: 0, invalid: 1, created: 1, failed: 1 });
  });
});
