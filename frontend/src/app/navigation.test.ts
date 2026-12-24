import { describe, expect, it } from "vitest";
import { MANAGE, MY, REDIRECTS } from "./navigation";

describe("page addresses", () => {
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
    expect(REDIRECTS["/admin/insights/reports"]).toBe("/admin/results/reports");
    expect(REDIRECTS["/admin/reports"]).toBe("/admin/results/reports");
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
