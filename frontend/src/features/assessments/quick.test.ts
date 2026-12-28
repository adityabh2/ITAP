import { describe, expect, it } from "vitest";
import { whenText } from "@/features/assessment-automation/model";
import { audienceTargets, endsMonth, newQuick, pickOf, quickProblem, ruleBody, whenOf, type Quick } from "./quick";

const ok = { total: 4, bare: 0, short: null, minutes: 30, questions: 20 };
const q = (o: Partial<Quick> = {}): Quick => ({ ...newQuick(), department_ids: [1], name: "Check", date: "2027-01-31", ...o });

describe("Quick Create", () => {
  it("takes the rhythm from the first date", () => {
    expect(whenOf(q({ often: "once" }))).toBeNull();
    expect(whenOf(q({ often: "weekly" }))).toMatchObject({ trigger: "weekly", weekday: 6, starts_on: "2027-01-31", ends_on: null });  // a Sunday
    expect(whenOf(q({ often: "monthly", until: "2027-12-31" }))).toMatchObject({ month_day: 31, ends_on: "2027-12-31" });
  });
  it("can always mean the last day of the month", () => {
    expect(endsMonth("2027-04-30") && endsMonth("2027-02-28")).toBe(true);
    expect(endsMonth("2027-01-31") || endsMonth("2027-04-29")).toBe(false);   // the 31st means the last day already
    expect(whenOf(q({ often: "monthly", date: "2027-04-30", last_day: true }))?.month_day).toBe(31);
    expect(whenOf(q({ often: "monthly", date: "2027-04-30" }))?.month_day).toBe(30);
    expect(whenOf(q({ often: "monthly", date: "2027-04-12", last_day: true }))?.month_day).toBe(12);  // the date was changed afterwards
  });
  it("is described in words", () => {
    const say = (month_day: number) => whenText("monthly", { month_day, weekday: 0, open_after_days: 0, time: "10:00" });
    expect([say(5), say(30), say(31)]).toEqual(["The 5th of every month at 10:00", "The 30th (or last day) of every month at 10:00", "The last day of every month at 10:00"]);
  });
  it("needs a shared template to repeat", () => {
    expect(quickProblem(2, q({ often: "weekly" }), { ...ok, mine: true })).toMatch(/only yours/);
    expect(quickProblem(2, q(), { ...ok, mine: true })).toBeNull();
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
  it("takes questions written by hand for one examination only", () => {
    const own = q({ own: true });
    expect(quickProblem(1, own, ok)).toBe("Write or pick at least one question");
    expect(quickProblem(1, { ...own, question_ids: [5] }, { ...ok, questions: 0 })).toBeNull();
    expect(quickProblem(2, { ...own, question_ids: [5], often: "weekly" }, ok)).toMatch(/one time only/);
  });
  it("turns a campaign's people into a choice and back", () => {
    const none = { department_ids: [], designation_ids: [], user_ids: [] };
    expect(pickOf({ ...none, department_ids: [2], exclude_user_ids: [9] })).toMatchObject({ who: "department", department_ids: [2], exclude_user_ids: [9] });
    expect(pickOf({ ...none, all_employees: true })?.who).toBe("all");
    expect(pickOf({ ...none, department_ids: [2], user_ids: [3] })).toBeNull();  // more than one way: never half-filled
    expect(audienceTargets({ who: "people", department_ids: [2], designation_ids: [], user_ids: [3], exclude_user_ids: [] })).toMatchObject({ department_ids: [], user_ids: [3], all_employees: false });
  });
  it("carries the campaign into a repeating rule", () => {
    expect(ruleBody(q({ often: "weekly", campaign_id: 4 }), {} as any, "standard")).toMatchObject({ exam_campaign_id: 4 });
  });
  it("sends personal skills as an empty list and keeps the approval choice", () => {
    const cfg = { questions: 20, duration_minutes: 30, mode: "proctored", unique_papers: true, allow_repeats: false } as any;
    expect(ruleBody(q({ often: "fortnightly", skill_ids: [3] }), cfg, "standard")).toMatchObject({ trigger: "fortnightly", skill_ids: [], needs_approval: true, prepare_days: 3 });
  });
});
