import { describe, expect, it } from "vitest";
import { flagNoticeText, learningSlices, skillExtremes, trendLabel, profileSteps } from "./personal";

describe("trendLabel", () => {
  it("describes the change in plain words", () => {
    expect(trendLabel(null)).toBe("Not enough results yet");
    expect(trendLabel(6.4)).toBe("Up 6.4 points");
    expect(trendLabel(-3)).toBe("Down 3 points");
    expect(trendLabel(0)).toBe("No change");
  });
});

describe("flagNoticeText", () => {
  const base = { attempt_id: 1, assessment: "Weekly check", at: "2026-12-07T05:00:00Z", events: 2, outcome_text: null, auto_submitted: false };
  it("says how many events and the review stage, never 'cheating'", () => {
    expect(flagNoticeText({ ...base, stage: "under_review" })).toBe("2 events were recorded during Weekly check — under review");
    expect(flagNoticeText({ ...base, events: 1, stage: "new" })).toBe("1 event was recorded during Weekly check — waiting for review");
    expect(flagNoticeText({ ...base, stage: "new" }).toLowerCase()).not.toContain("cheat");
  });
  it("shows the outcome once reviewed", () => {
    expect(flagNoticeText({ ...base, stage: "reviewed", outcome_text: "Reviewed — no action needed" }))
      .toBe("2 events were recorded during Weekly check — Reviewed — no action needed");
  });
  it("mentions an automatic submission", () => {
    expect(flagNoticeText({ ...base, events: 0, stage: "reviewed", auto_submitted: true }))
      .toBe("Weekly check was submitted automatically by a security rule");
    expect(flagNoticeText({ ...base, stage: "new", auto_submitted: true }))
      .toBe("2 events were recorded during Weekly check — waiting for review. The attempt was submitted automatically by a security rule");
  });
});

describe("learningSlices", () => {
  it("counts modules by progress status", () => {
    const items = [{ progress: { status: "completed" } }, { progress: { status: "in_progress" } }, { progress: null }, { progress: { status: "not_started" } }];
    expect(learningSlices(items)).toEqual([
      { label: "Completed", value: 1 }, { label: "In progress", value: 1 }, { label: "Not started", value: 2 },
    ]);
  });
});

describe("skillExtremes", () => {
  it("picks strongest and weakest by latest percent; one skill gives no weakest", () => {
    const s = [{ skill: "A", latest: 40 }, { skill: "B", latest: 90 }, { skill: "C", latest: 65 }] as any;
    expect(skillExtremes(s)).toEqual({ strongest: "B", weakest: "A" });
    expect(skillExtremes([{ skill: "A", latest: 40 }] as any)).toEqual({ strongest: "A", weakest: null });
    expect(skillExtremes([])).toEqual({ strongest: null, weakest: null });
  });
});

describe("profileSteps", () => {
  it("counts a level for every skill, and years for at least one", () => {
    const open = (topics: any[], me: any = { department: "Cloud", designation: "Engineer" }) => profileSteps(me, topics).filter((s) => !s.done).map((s) => s.label);
    expect(open([], null)).toEqual(["Department", "Designation", "Skills", "Level of each skill", "Years of experience"]);
    expect(open([{ level: 2, years: 0 }, { level: null }])).toEqual(["Level of each skill"]);
    expect(open([{ level: 2, years: 3 }])).toEqual([]);
  });
});
