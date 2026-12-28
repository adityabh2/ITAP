import { describe, expect, it } from "vitest";
import { ADMIN_MENU, EMPLOYEE_MENU, PAGE_INFO, adminMenu, inWorkspace, itemHref, locate, menuFor, workspaceHome, workspacesOf } from "./menu";
import { homePathFor, layoutKindFor } from "./navigation";

const can = (...held: string[]) => (...asked: string[]) => asked.some((p) => held.includes(p));
const all = () => true;

describe("menus", () => {
  const labels = (g: { label: string; items: { label: string }[] }[]) => g.map((x) => [x.label, x.items.map((i) => i.label)]);
  const admin = [["Users & Permissions", "Automation Settings", "AI Settings", "Notification Settings", "Proctoring Policies", "Audit Logs", "Organisation Settings"]];
  it("keeps the internal and the recruitment workspace apart, with administration in both", () => {
    expect(labels(inWorkspace(adminMenu(all), "internal"))).toEqual([
      ["Overview", ["Dashboard"]],
      ["People", ["People & Onboarding", "Employees", "Departments", "Designations"]],
      ["Skills & Learning", ["Skills & Modules"]],
      ["Examinations", ["Examination Creation", "Examination Campaigns", "Examination Calendar", "Question Bank"]],
      ["Performance", ["Results & Performance", "Employee Development", "Reports"]],
      ["Integrity", ["Proctoring", "Incidents", "Reviews"]],
      ["Administration", admin[0]],
    ]);
    expect(labels(inWorkspace(adminMenu(all), "recruitment"))).toEqual([
      ["Overview", ["Recruitment Dashboard"]],
      ["Hiring", ["Jobs", "Candidates", "Resume Management", "Resume Analysis", "Candidate Skills"]],
      ["Assessments", ["Assessment Creation", "Examination Results"]],
      ["Evaluation", ["Candidate Evaluation", "Recruitment Pipeline", "Reports"]],
      ["Administration", admin[0]],
    ]);
  });
  it("gives people who do not take examinations no employee pages, only their account", () => {
    const mine = (joins: boolean) => menuFor(can("recruitment.manage"), true, joins).flatMap((g) => g.items.map((i) => i.path)).filter((p) => p.startsWith("/my") || p === "/notifications");
    expect(mine(false).sort()).toEqual(["/my/profile", "/notifications"]);
    expect(mine(true)).toContain("/my/exams");
  });
  it("offers the switch only to people who work in both workspaces", () => {
    expect(workspacesOf(menuFor(all, true))).toEqual(["internal", "recruitment"]);
    const recruiter = can("recruitment.manage", "recruitment.review");
    expect(workspacesOf(menuFor(recruiter, true))).toEqual(["recruitment"]);
    expect(workspacesOf(menuFor(can(), false))).toEqual([]);
    expect(workspaceHome(menuFor(all, true), "recruitment", all)).toBe("/admin/recruitment/overview");
    expect(workspaceHome(menuFor(all, true), "internal", all)).toBe("/admin");
    expect(menuFor(can(), false)[0].items.map((i) => i.label)).toEqual(["My Home", "My Skills", "My Examinations", "My Performance", "Notifications", "My Profile"]);
  });
  it("points only at pages that exist, and leaves no page out", () => {
    const listed = [...ADMIN_MENU.flatMap((g) => g.items), ...EMPLOYEE_MENU].flatMap((i) => [i.path, ...(i.with ?? [])]);
    for (const p of listed) expect(PAGE_INFO[p], p).toBeTruthy();
    expect(new Set(listed).size).toBe(listed.length);  // no page twice
    // The inbox inside the notification settings is the same page as /notifications.
    expect(Object.keys(PAGE_INFO).filter((p) => !listed.includes(p))).toEqual(["/admin/notifications/inbox"]);
  });
  it("shows only what the person may open, and leads to a page they can open", () => {
    const g = adminMenu(can("exams.review"));
    expect(g.map((x) => x.label)).toEqual(["Overview", "Performance", "Integrity"]);
    expect(g[0].items.map((i) => i.label)).toEqual(["Review Desk"]);
    const auditor = adminMenu(can("audit.view")).find((x) => x.key === "settings")!;
    expect(itemHref(auditor.items.at(-1)!, can("audit.view"))).toBe("/admin/system/audit");
    expect(auditor.items.map((i) => i.label)).toEqual(["Automation Settings", "Audit Logs"]);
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
    expect(at("/admin/assess/create")).toEqual(["assessments", "Examination Creation", false]);
    expect(at("/admin/assess/modules/4")).toEqual(["skills", "Skills & Modules", false]);
    expect(at("/admin/recruitment/jobs/4")).toEqual(["r-hiring", "Jobs", false]);
    expect(at("/admin/results/employees/9")).toEqual(["performance", "Results & Performance", false]);
    expect(at("/my/results/5")).toEqual(["me", "My Examinations", false]);
    expect(at("/nowhere")).toBeNull();
  });
});
