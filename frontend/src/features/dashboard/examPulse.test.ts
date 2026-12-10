import { describe, expect, it } from "vitest";
import { change } from "./ExamPulse";

describe("dashboard comparison with the period before", () => {
  it("is empty when either period has nothing to compare", () => {
    expect(change(80, null)).toBeNull();
    expect(change(null, 80)).toBeNull();
    expect(change(4, 0, true)).toBeNull();
  });
  it("gives points for scores and percent for counts", () => {
    expect(change(82.5, 80)).toBe(2.5);
    expect(change(6, 4, true)).toBe(50);
    expect(change(3, 4, true)).toBe(-25);
  });
});

import { countable } from "@/components/dashboard/KpiTile";

describe("KPI counters", () => {
  it("animate numbers and percentages but never a missing value", () => {
    expect(countable(12)).toEqual({ value: 12, decimals: 0, suffix: "" });
    expect(countable("84.5%")).toEqual({ value: 84.5, decimals: 1, suffix: "%" });
    expect(countable("—")).toBeNull();
    expect(countable(null)).toBeNull();
  });
});

import { activeNow, completionRate } from "./ExamPulse";

describe("the four key figures", () => {
  const activity = { scheduled: 2, available: 3, in_progress: 1, completed: 12, missed: 2 };
  it("completion rate is completed out of everything assigned, and a dash when nothing was assigned", () => {
    expect(completionRate(activity)).toBe(60);
    expect(completionRate({ scheduled: 0, available: 0, in_progress: 0, completed: 0, missed: 0 })).toBeNull();
    expect(completionRate(undefined)).toBeNull();
  });
  it("active examinations are the ones people can sit now", () => {
    expect(activeNow(activity)).toBe(4);
    expect(activeNow(undefined)).toBe(0);
  });
});
