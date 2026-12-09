import { describe, expect, it } from "vitest";
import { heat, pct, shiftMonth, statusOf, trendOf, weekLabel } from "./centre";

describe("performance centre helpers", () => {
  it("never shows a missing score as zero", () => {
    expect(pct(null)).toBe("—");
    expect(pct(undefined)).toBe("—");
    expect(pct(0)).toBe("0%");
    expect(pct(84.25)).toBe("84.3%");
  });
  it("buckets scores for the heatmap, with no bucket for no data", () => {
    expect(heat(null).level).toBe("none");
    expect(heat(92).level).toBe("excellent");
    expect(heat(75).level).toBe("good");
    expect(heat(60).level).toBe("fair");
    expect(heat(49.9).level).toBe("low");
    expect(heat(92).label).toMatch(/excellent/i);
  });
  it("labels trends and statuses, including the empty ones", () => {
    expect(trendOf("improving").label).toBe("Improving");
    expect(trendOf(null).label).toBe("Not enough data");
    expect(statusOf("attention").label).toBe("Needs attention");
    expect(statusOf("no_exams").label).toBe("No examinations");
  });
  it("formats a week and steps months across a year end", () => {
    expect(weekLabel("2026-11-30", "2026-12-06")).toBe("30 Nov – 6 Dec 2026");
    expect(shiftMonth("2026-12", 1)).toBe("2027-01");
    expect(shiftMonth("2026-01", -1)).toBe("2025-12");
  });
});
