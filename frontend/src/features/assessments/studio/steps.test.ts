// @vitest-environment jsdom
import { beforeEach, describe, expect, it } from "vitest";
import { readLocalDraft } from "./draft";
import { LAST_STEP, STEPS, stepForErrors } from "./steps";

describe("Create Exam: five steps", () => {
  it("has the brief's five steps in order", () => {
    expect(STEPS.map((s) => s.title)).toEqual(["Examination Details", "Select Audience", "Questions and Settings", "Schedule", "Review and Publish"]);
    expect(LAST_STEP).toBe(4);
  });
  it("sends the admin to the first step that has a problem", () => {
    expect(stepForErrors({ name: "x", people: "y", opens: "z" })).toBe(0);
    expect(stepForErrors({ skills: "x" })).toBe(0);
    expect(stepForErrors({ people: "y", pool: "p" })).toBe(1);
    expect(stepForErrors({ pool: "p", closes: "c" })).toBe(2);
    expect(stepForErrors({ opens: "o" })).toBe(3);
    expect(stepForErrors({ closes: "c" })).toBe(3);
    expect(stepForErrors({ until: "u" })).toBe(3);
    expect(stepForErrors({})).toBe(4);
  });
});

describe("drafts saved by the three-step builder", () => {
  const KEY = "itap.examStudio.draft.v1";
  const cfg = { level: "intermediate", mix_shares: { easy: 0.3, medium: 0.5, hard: 0.2 } };
  beforeEach(() => localStorage.clear());
  it.each([[0, 0], [1, 2], [2, 3]])("old step %i reopens on new step %i", (old, now) => {
    localStorage.setItem(KEY, JSON.stringify({ v: 1, cfg, step: old }));
    expect(readLocalDraft()?.step).toBe(now);
  });
  it("leaves a five-step draft where it was", () => {
    localStorage.setItem(KEY, JSON.stringify({ v: 1, cfg, step: 4, steps: 5 }));
    expect(readLocalDraft()?.step).toBe(4);
  });
});
