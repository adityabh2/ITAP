import { describe, expect, it } from "vitest";
import { newQuick, quickProblem, ruleBody, whenOf, type Quick } from "./quick";

const ok = { total: 4, bare: 0, short: null, minutes: 30, questions: 20 };
const q = (o: Partial<Quick> = {}): Quick => ({ ...newQuick(), department_ids: [1], name: "Check", date: "2027-01-31", ...o });

describe("Quick Create", () => {
  it("takes the rhythm from the first date", () => {
    expect(whenOf(q({ often: "once" }))).toBeNull();
    expect(whenOf(q({ often: "weekly" }))).toMatchObject({ trigger: "weekly", weekday: 6, starts_on: "2027-01-31", ends_on: null });  // a Sunday
    expect(whenOf(q({ often: "monthly", until: "2027-12-31" }))).toMatchObject({ month_day: 31, ends_on: "2027-12-31" });
  });
  it("says what is missing, step by step", () => {
    expect(quickProblem(0, q({ department_ids: [] }), ok)).toBe("Choose at least one department");
    expect(quickProblem(0, q(), { ...ok, total: 0 })).toMatch(/Nobody/);
    expect(quickProblem(0, q(), { ...ok, total: null })).toMatch(/Still counting/);
    expect(quickProblem(1, q({ name: " " }), ok)).toBe("Give the examination a name");
    expect(quickProblem(1, q({ personal: false }), ok)).toBe("Choose at least one skill");
    expect(quickProblem(1, q(), { ...ok, bare: 1 })).toMatch(/without skills/);
    expect(quickProblem(1, q(), { ...ok, short: "Questions needed" })).toBeNull();  // a draft may still be saved
    expect(quickProblem(2, q(), { ...ok, short: "Questions needed" })).toBe("Questions needed");
    expect(quickProblem(2, q({ often: "weekly" }), { ...ok, short: "Questions needed" })).toBeNull();
    expect(quickProblem(2, q({ date: "2020-01-01" }), ok)).toBe("That time has passed");
    expect(quickProblem(2, q({ often: "weekly", until: "2027-01-01" }), ok)).toMatch(/before the first/);
    expect(quickProblem(2, q({ start: "now", date: "" }), ok)).toBeNull();
    for (const s of [0, 1, 2]) expect(quickProblem(s, q(), ok)).toBeNull();
  });
  it("sends personal skills as an empty list and keeps the approval choice", () => {
    const cfg = { questions: 20, duration_minutes: 30, mode: "proctored", unique_papers: true, allow_repeats: false } as any;
    expect(ruleBody(q({ often: "fortnightly", skill_ids: [3] }), cfg, "standard")).toMatchObject({ trigger: "fortnightly", skill_ids: [], needs_approval: true, prepare_days: 3 });
  });
});
