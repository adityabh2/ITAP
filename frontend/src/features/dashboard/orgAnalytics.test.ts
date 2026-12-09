import { describe, expect, it } from "vitest";
import { analyticsQuery, peopleSplit, FILTER_KEYS } from "./orgAnalytics";

describe("analyticsQuery", () => {
  it("keeps only the known filters with a value, in a stable order", () => {
    expect(analyticsQuery({ user_id: "9", department_id: "4", start: "2026-12-01", end: "", tab: "x" } as any))
      .toBe("?start=2026-12-01&department_id=4&user_id=9");
  });
  it("is empty without filters", () => {
    expect(analyticsQuery({})).toBe("");
  });
  it("lists every dashboard filter", () => {
    expect(FILTER_KEYS).toEqual(["start", "end", "department_id", "designation_id", "user_id", "module_id", "assessment_id"]);
  });
});

describe("peopleSplit", () => {
  const p = (user_id: number, average_percent: number) => ({ user_id, name: `P${user_id}`, average_percent, attempts: 1 });
  it("never shows a person in both lists", () => {
    const out = peopleSplit({ top: [p(1, 90), p(2, 60)], needs_improvement: [p(2, 60), p(3, 10)] });
    expect(out.needs.map((x) => x.user_id)).toEqual([3]);
    expect(out.top.map((x) => x.user_id)).toEqual([1, 2]);
  });
  it("handles a missing block", () => {
    expect(peopleSplit(undefined)).toEqual({ top: [], needs: [] });
  });
});
