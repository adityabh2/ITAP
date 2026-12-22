import { describe, expect, it } from "vitest";
import { MANAGE, MY, REDIRECTS } from "./navigation";

const sidebar = (list: typeof MANAGE) => list.filter((e) => !e.hidden && !e.reviewerOnly).map((e) => e.label);

describe("TALVO navigation", () => {
  it("gives administrators the sections of the brief (with Recruitment), in order", () => {
    expect(sidebar(MANAGE)).toEqual(["Dashboard", "Employees", "Departments", "Modules", "Examinations", "Question Bank", "Recruitment",
      "Results & Performance", "Proctoring & Activity", "Notifications", "Settings"]);
  });
  it("gives employees their seven sections, in order", () => {
    expect(sidebar(MY)).toEqual(["Dashboard", "My Modules", "My Examinations", "My Results", "My Performance", "Profile", "Help & Support"]);
  });
  it("opens the performance centre first under Results & Performance", () => {
    const results = MANAGE.find((e) => e.to === "/admin/results")!;
    expect(results.tabs![0].key).toBe("employees");
    expect(REDIRECTS["/admin/people/departments"]).toBe("/admin/departments");
  });
  it("keeps every screen that existed before reachable", () => {
    const keys = MANAGE.flatMap((e) => (e.tabs ?? []).map((t) => `${e.to}/${t.key}`));
    for (const k of ["/admin/learning/modules", "/admin/learning/skills", "/admin/bank/questions", "/admin/bank/generator",
      "/admin/exams/assessments", "/admin/exams/calendar", "/admin/exams/allocation", "/admin/results/reports",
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
    expect(REDIRECTS["/admin/insights/reports"]).toBe("/admin/results/reports");
    expect(REDIRECTS["/admin/system/email"]).toBe("/admin/notifications/email");
    expect(REDIRECTS["/my/progress/performance"]).toBe("/my/insights/performance");
    // No redirect may point at another redirect or at itself.
    for (const [from, to] of Object.entries(REDIRECTS)) { expect(REDIRECTS[to], `${from} -> ${to}`).toBeUndefined(); }
  });
});
