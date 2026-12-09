import { describe, expect, it } from "vitest";
import { parseFilters, rangeFor, serializeFilters } from "./useUrlFilters";

describe("rangeFor", () => {
  const today = new Date(2026, 11, 9); // Wednesday 9 December 2026
  it("week runs Monday to Sunday of the current week", () => {
    expect(rangeFor("week", today)).toEqual({ start: "2026-12-07", end: "2026-12-13" });
  });
  it("week that starts in the previous month ends seven days later", () => {
    expect(rangeFor("week", new Date(2026, 11, 2))).toEqual({ start: "2026-11-30", end: "2026-12-06" });
    expect(rangeFor("week", new Date(2027, 0, 1))).toEqual({ start: "2026-12-28", end: "2027-01-03" });
  });
  it("month covers the whole calendar month", () => {
    expect(rangeFor("month", today)).toEqual({ start: "2026-12-01", end: "2026-12-31" });
    expect(rangeFor("month", new Date(2027, 1, 3))).toEqual({ start: "2027-02-01", end: "2027-02-28" });
  });
  it("quarter covers the calendar quarter", () => {
    expect(rangeFor("quarter", today)).toEqual({ start: "2026-10-01", end: "2026-12-31" });
  });
  it("custom passes the given dates through", () => {
    expect(rangeFor("custom", today, { start: "2026-01-05", end: "2026-02-01" })).toEqual({ start: "2026-01-05", end: "2026-02-01" });
  });
});

describe("parseFilters / serializeFilters", () => {
  it("reads only the known keys and drops empty values", () => {
    const sp = new URLSearchParams("department_id=4&user_id=&x=1&start=2026-12-01");
    expect(parseFilters(sp, ["department_id", "user_id", "start"])).toEqual({ department_id: "4", start: "2026-12-01" });
  });
  it("writes a patch over existing params and removes cleared keys", () => {
    const sp = new URLSearchParams("department_id=4&tab=x");
    const next = serializeFilters(sp, { department_id: undefined, user_id: "9" });
    expect(next.toString()).toBe("tab=x&user_id=9");
  });
});
