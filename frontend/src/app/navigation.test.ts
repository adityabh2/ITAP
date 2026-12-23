import { describe, expect, it } from "vitest";
import { MANAGE, MY, REDIRECTS, workspaceAt, workspaceHome, workspaceNav, workspacesFor, type NavEntry } from "./navigation";

const sidebar = (list: typeof MANAGE) => list.filter((e) => !e.hidden && !e.reviewerOnly).map((e) => e.label);

describe("TALVO navigation", () => {
  const top = (list: NavEntry[]) => list.map((e) => e.label);
  it("gives the administrator every section of the brief, in order", () => {
    const { main, secondary } = workspaceNav("employees");
    expect(top(main)).toEqual(["Dashboard", "Employees", "Departments", "Designations", "Skills & Modules", "Internal Exams", "Question Bank",
      "Results & Performance", "Proctoring", "Recruitment", "Reports"]);
    expect(secondary.map((e) => e.label)).toEqual(["Notifications", "Settings"]);
  });
  it("gives the Recruitment workspace its eight sections", () => {
    expect(top(workspaceNav("recruitment").main)).toEqual(["Dashboard", "Jobs", "Candidates", "Assessments", "Invitations", "Results", "Pipeline", "Reports"]);
  });
  it("loses no page: every administrator entry is in exactly one menu", () => {
    const listed = [...workspaceNav("employees").main, ...workspaceNav("employees").secondary].map((e) => e.to);
    expect([...listed].sort()).toEqual(MANAGE.filter((e) => !e.reviewerOnly).map((e) => e.to).sort());
    expect(workspaceNav("recruitment").main.length).toBe(MANAGE.find((e) => e.to === "/admin/recruitment")!.tabs!.length);
  });
  it("offers a workspace only to people who can use it", () => {
    const can = (...held: string[]) => (...asked: string[]) => asked.some((p) => held.includes(p));
    expect(workspacesFor(can("employees.manage", "recruitment.manage"))).toEqual(["employees", "recruitment"]);
    expect(workspacesFor(can("recruitment.review"))).toEqual(["recruitment"]);
    expect(workspacesFor(can("assessments.manage"))).toEqual(["employees"]);
    expect(workspaceHome("employees", can("assessments.manage", "recruitment.manage"))).toBe("/admin/exams");
  });
  it("follows the address, and keeps the last workspace on pages both share", () => {
    const both = ["employees", "recruitment"] as const;
    expect(workspaceAt("/admin/recruitment/jobs/4", [...both], "employees")).toBe("recruitment");
    expect(workspaceAt("/admin/people/employees", [...both], "recruitment")).toBe("employees");
    expect(workspaceAt("/admin/system/settings", [...both], "recruitment")).toBe("recruitment");
    expect(workspaceAt("/my/exams", [...both], "recruitment")).toBe("recruitment");
    expect(workspaceAt("/my/exams", [...both], null)).toBe("employees");
    expect(workspaceAt("/my", ["recruitment"], null)).toBe("recruitment");
  });
  it("gives employees their sections, in order", () => {
    expect(sidebar(MY)).toEqual(["Dashboard", "My Expertise", "Modules", "Exams", "Results", "Performance", "Notifications", "Profile", "Help & Support"]);
  });
  it("opens the performance centre first under Performance", () => {
    const results = MANAGE.find((e) => e.to === "/admin/results")!;
    expect(results.tabs![0].key).toBe("employees");
    expect(REDIRECTS["/admin/people/departments"]).toBe("/admin/departments");
  });
  it("keeps every screen that existed before reachable", () => {
    const keys = MANAGE.flatMap((e) => (e.tabs ?? []).map((t) => `${e.to}/${t.key}`));
    for (const k of ["/admin/learning/modules", "/admin/learning/skills", "/admin/bank/questions", "/admin/bank/generator",
      "/admin/exams/assessments", "/admin/exams/calendar", "/admin/exams/allocation",
      "/admin/results/department-intelligence", "/admin/notifications/email", "/admin/system/audit", "/admin/system/automation"]) {
      expect(keys).toContain(k);
    }
    const mine = MY.flatMap((e) => (e.tabs ?? []).map((t) => `${e.to}/${t.key}`));
    for (const k of ["/my/progress/results", "/my/insights/performance", "/my/insights/skills", "/my/insights/development",
      "/my/insights/goals", "/my/insights/work"]) expect(mine).toContain(k);
  });
  it("redirects the old addresses", () => {
    expect(REDIRECTS["/admin/assess/modules"]).toBe("/admin/learning/modules");
    expect(REDIRECTS["/admin/assess/assessments"]).toBe("/admin/exams/assessments");
    expect(REDIRECTS["/admin/assess/questions"]).toBe("/admin/bank/questions");
    expect(REDIRECTS["/admin/assess"]).toBe("/admin/exams");
    expect(REDIRECTS["/admin/insights/reports"]).toBe("/admin/reports");
    expect(REDIRECTS["/admin/results/reports"]).toBe("/admin/reports");
    expect(REDIRECTS["/admin/people/designations"]).toBe("/admin/designations");
    // ...and none may hide a page that exists.
    const pages = [...MANAGE, ...MY].flatMap((e) => [e.to, ...(e.tabs ?? []).map((t) => `${e.to}/${t.key}`)]);
    for (const from of Object.keys(REDIRECTS)) expect(pages, from).not.toContain(from);
    expect(REDIRECTS["/admin/system/email"]).toBe("/admin/notifications/email");
    expect(REDIRECTS["/my/progress/performance"]).toBe("/my/insights/performance");
    // No redirect may point at another redirect or at itself.
    for (const [from, to] of Object.entries(REDIRECTS)) { expect(REDIRECTS[to], `${from} -> ${to}`).toBeUndefined(); }
  });
});
