import { describe, expect, it } from "vitest";
import { ADMIN_MENU, EMPLOYEE_MENU, PAGE_INFO, RECRUITER_MENU, adminMenu, itemHref, locate, menuFor } from "./menu";
import { homePathFor, layoutKindFor } from "./navigation";

const can = (...held: string[]) => (...asked: string[]) => asked.some((p) => held.includes(p));
const all = () => true;

describe("menus", () => {
  it("gives the administrator the sections of the brief, in order", () => {
    expect(adminMenu(all).map((g) => [g.label, g.items.map((i) => i.label)])).toEqual([
      ["Overview", ["Dashboard"]],
      ["People", ["People & Onboarding", "Employees", "Departments", "Designations", "Organisation"]],
      ["Skills & Learning", ["Skill Catalogue", "Department Skills", "Designation Skills", "Learning Modules"]],
      ["Assessments", ["Internal Campaigns", "Examination Calendar", "Assessment Automation", "Question Bank", "Question Papers"]],
      ["Performance", ["Employee Performance", "Results", "Monthly Reviews", "Development Progress", "Goals"]],
      ["Recruitment", ["Recruitment Dashboard", "Jobs", "Candidates", "Assessments", "Results", "Pipeline", "Reports"]],
      ["Integrity & Proctoring", ["Overview", "Live Sessions", "Incidents", "Reviews", "Evidence", "Policies", "Audit Reports"]],
      ["Settings", ["Organisation Settings", "Automation Control Centre", "Notifications", "Assessment Defaults", "Access and Permissions"]],
    ]);
  });
  it("gives employees six entries and recruiters five", () => {
    expect(menuFor(can(), false)[0].items.map((i) => i.label)).toEqual(["My Home", "My Skills", "My Examinations", "My Performance", "Notifications", "My Profile"]);
    const recruiter = menuFor(can("recruitment.manage", "recruitment.review"), true);
    expect(recruiter[0].items.map((i) => i.label)).toEqual(["Overview", "Jobs", "Candidates", "Assessments", "Reports"]);
  });
  it("points only at pages that exist, and leaves no page out", () => {
    const listed = [...ADMIN_MENU.flatMap((g) => g.items), ...EMPLOYEE_MENU].flatMap((i) => [i.path, ...(i.with ?? [])]);
    for (const p of [...listed, ...RECRUITER_MENU.flatMap((i) => [i.path, ...(i.with ?? [])])]) expect(PAGE_INFO[p], p).toBeTruthy();
    expect(new Set(listed).size).toBe(listed.length);  // no page twice
    // The inbox inside the notification settings is the same page as /notifications.
    expect(Object.keys(PAGE_INFO).filter((p) => !listed.includes(p))).toEqual(["/admin/notifications/inbox"]);
  });
  it("shows only what the person may open, and leads to a page they can open", () => {
    const g = adminMenu(can("exams.review"));
    expect(g.map((x) => x.label)).toEqual(["Overview", "Performance", "Integrity & Proctoring"]);
    expect(g[0].items.map((i) => i.label)).toEqual(["Review Desk"]);
    const auditor = adminMenu(can("audit.view")).find((x) => x.key === "settings")!;
    expect(itemHref(auditor.items[0], can("audit.view"))).toBe("/admin/system/audit");
    expect(auditor.items.map((i) => i.label)).toContain("Automation Control Centre");
  });
  it("every landing page is in that person's menu", () => {
    for (const held of [["employees.manage", "reports.view"], ["exams.review"], ["recruitment.manage", "recruitment.review"], ["assessments.manage"], []]) {
      const c = can(...held), manages = layoutKindFor(c) !== "employee";
      const home = homePathFor(c), groups = menuFor(c, manages);
      expect(groups.some((g) => g.items.some((i) => [i.path, ...(i.with ?? [])].some((p) => p === home || p.startsWith(`${home}/`)))), `${held} -> ${home}`).toBe(true);
    }
  });
  it("knows which entry a page belongs to", () => {
    const at = (p: string) => { const x = locate(p, menuFor(all, true)); return x && [x.group!.key, x.item.label, !!x.page]; };
    expect(at("/admin")).toEqual(["overview", "Dashboard", true]);
    expect(at("/admin/bank/generator")).toEqual(["assessments", "Question Bank", true]);
    expect(at("/admin/employees/12")).toEqual(["people", "Employees", false]);
    expect(at("/admin/departments/3")).toEqual(["people", "Departments", false]);
    expect(at("/admin/assess/create")).toEqual(["assessments", "Internal Campaigns", false]);
    expect(at("/admin/assess/modules/4")).toEqual(["skills", "Learning Modules", false]);
    expect(at("/admin/recruitment/jobs/4")).toEqual(["recruitment", "Jobs", false]);
    expect(at("/admin/results/employees/9")).toEqual(["performance", "Employee Performance", false]);
    expect(at("/my/results/5")).toEqual(["me", "My Examinations", false]);
    expect(at("/nowhere")).toBeNull();
  });
});
