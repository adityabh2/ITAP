import { describe, expect, it } from "vitest";
import { countable } from "@/components/dashboard/KpiTile";
import { change, completionOf, homeQuery, openOf } from "./summary";

describe("dashboard figures", () => {
  it("compare with the period before only when both have a value", () => {
    expect(change(80, null)).toBeNull();
    expect(change(null, 80)).toBeNull();
    expect(change(82.5, 80)).toBe(2.5);
  });
  it("completion counts only examinations whose time is over", () => {
    expect(completionOf({ completed: 3, missed: 1 })).toBe(75);
    expect(completionOf({ completed: 0, missed: 0 })).toBeNull();
    expect(openOf({ assigned: 5, completed: 3, missed: 1 })).toBe(1);
  });
  it("ask the server only for what the page draws, with the filters that have a value", () => {
    expect(homeQuery({ user_id: "9", department_id: "4", start: "2026-12-01", end: "", tab: "x" } as any, ["overview", "summary"]))
      .toBe("?start=2026-12-01&department_id=4&user_id=9&sections=overview%2Csummary");
  });
  it("animate numbers and percentages but never a missing value", () => {
    expect(countable(12)).toEqual({ value: 12, decimals: 0, suffix: "" });
    expect(countable("84.5%")).toEqual({ value: 84.5, decimals: 1, suffix: "%" });
    expect(countable("—")).toBeNull();
    expect(countable(null)).toBeNull();
  });
});
