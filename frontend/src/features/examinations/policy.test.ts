import { describe, expect, it } from "vitest";
import { policySentence, readAutoSubmit, warningCopy } from "./policy";

const TAB = ["warn", "final_warn", "submit"];

describe("readAutoSubmit", () => {
  it("reads security.auto_submit and treats a missing flag as unknown", () => {
    expect(readAutoSubmit({ security: { auto_submit: true } })).toBe(true);
    expect(readAutoSubmit({ security: { auto_submit: false } })).toBe(false);
    expect(readAutoSubmit({ security: {} })).toBeUndefined();
    expect(readAutoSubmit({ security: null })).toBeUndefined();
    expect(readAutoSubmit({ auto_submit: true })).toBe(true);
  });
});

describe("policySentence", () => {
  it("keeps Submit only when auto-submit is on", () => {
    expect(policySentence(TAB, true)).toBe("Warning → Final warning → Submit");
  });
  it("never says Submit when auto-submit is off", () => {
    const s = policySentence(TAB, false);
    expect(s).toBe("Warning → Final warning (flagged for review)");
    expect(s).not.toMatch(/submit/i);
    expect(policySentence(["warn", "submit"], false)).toBe("Warning → Final warning (flagged for review)");
    expect(policySentence(["warn", "warn", "final_warn"], false)).toBe("Warning → Warning → Final warning");
  });
  it("does not promise either outcome when the server did not say", () => {
    expect(policySentence(TAB, undefined)).toBe("Warning → Final warning → Final warning or automatic submission, as set for this assessment");
  });
});

describe("warningCopy", () => {
  it("counts warnings against the policy and announces a real automatic submission", () => {
    const first = warningCopy({ action: "warn", occurrence: 1, steps: TAB, autoSubmit: true, eventLabel: "Tab switch" });
    expect(first.title).toBe("Warning 1 of 2");
    expect(first.body).not.toMatch(/next occurrence submits/);
    const second = warningCopy({ action: "final_warn", occurrence: 2, steps: TAB, autoSubmit: true, eventLabel: "Tab switch" });
    expect(second.title).toBe("Final warning 2 of 2");
    expect(second.body).toMatch(/next occurrence submits your examination automatically/);
  });
  it("with auto-submit off the last step is a flagged final warning and nothing mentions submission", () => {
    const third = warningCopy({ action: "final_warn", occurrence: 3, steps: TAB, autoSubmit: false, eventLabel: "Tab switch" });
    expect(third.title).toBe("Final warning 3 of 3");
    expect(third.body).toMatch(/flagged for review/);
    expect(third.body).not.toMatch(/submit/i);
    const later = warningCopy({ action: "final_warn", occurrence: 7, steps: TAB, autoSubmit: false, eventLabel: "Tab switch" });
    expect(later.title).toBe("Final warning 3 of 3");
  });
  it("infers auto-submit is off when the server downgrades a submit step", () => {
    const third = warningCopy({ action: "final_warn", occurrence: 3, steps: TAB, autoSubmit: undefined, eventLabel: "Tab switch" });
    expect(third.title).toBe("Final warning 3 of 3");
    expect(third.body).not.toMatch(/submit/i);
  });
  it("only says 'may' when the outcome is unknown", () => {
    const second = warningCopy({ action: "final_warn", occurrence: 2, steps: TAB, autoSubmit: undefined, eventLabel: "Tab switch" });
    expect(second.body).toMatch(/may submit your examination automatically/);
  });
});
