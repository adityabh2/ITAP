import { describe, expect, it } from "vitest";
import { emptyDraft, fromServer, issues, parseMinutes, toBody } from "./model";

const ready = () => {
  const d = emptyDraft();
  d.name = "Linux weekly";
  d.targets.department_ids = [3];
  d.settings.question_ids = [1, 2];
  return d;
};

describe("assessment studio model", () => {
  it("blocks publishing an empty draft and says which step fixes each problem", () => {
    const found = issues(emptyDraft());
    expect(found.filter((i) => i.blocking).map((i) => i.step)).toEqual(["basics", "audience", "questions"]);
  });

  it("a complete draft has no blocking issues; a missing schedule is only a warning", () => {
    const found = issues(ready(), { schedules: 0 });
    expect(found.filter((i) => i.blocking)).toEqual([]);
    expect(found.map((i) => i.step)).toEqual(["schedule"]);
  });

  it("unique papers need a blueprint and a failed server validation blocks", () => {
    const d = ready();
    d.settings.paper_mode = "unique";
    expect(issues(d).some((i) => i.step === "allocation" && i.blocking)).toBe(true);
    expect(issues(ready(), { validation: { ok: false, message: "pool too small" } }).find((i) => i.step === "allocation")?.message).toBe("pool too small");
  });

  it("validates scoring ranges", () => {
    const d = ready();
    d.settings.duration_minutes = 0;
    d.settings.pass_percentage = 120;
    d.settings.max_attempts = 21;
    expect(issues(d).filter((i) => i.step === "scoring")).toHaveLength(3);
  });

  it("builds the backend body: only the chosen question source is kept, numbers are numbers", () => {
    const d = ready();
    d.settings.blueprint = [{ skill_id: 1, count: "4" }];
    d.settings.duration_minutes = "45";
    d.reminders_text = "60, 15";
    const b = toBody(d, "questions");
    expect(b.settings.question_ids).toEqual([1, 2]);
    expect(b.settings.blueprint).toEqual([]);
    expect(b.settings.duration_minutes).toBe(45);
    expect(b.settings.reminders_minutes).toEqual([60, 15]);
    expect(b.settings.recording_enabled).toBe(false);
    expect(b.settings.studio.step).toBe("questions");
    d.question_mode = "blueprint";
    expect(toBody(d).settings.blueprint).toEqual([{ skill_id: 1, count: 4 }]);
    expect(toBody(d).settings.question_ids).toEqual([]);
  });

  it("round-trips a saved draft", () => {
    const d = ready();
    d.focus_skill_ids = [7];
    d.question_source = "ai";
    const back = fromServer({ id: 5, ...toBody(d) });
    expect(back.id).toBe(5);
    expect(back.focus_skill_ids).toEqual([7]);
    expect(back.question_source).toBe("ai");
    expect(back.question_mode).toBe("fixed");
  });

  it("parses reminder minutes", () => {
    expect(parseMinutes("1440, 60 15")).toEqual([1440, 60, 15]);
    expect(parseMinutes("ten")).toBeNull();
  });
});
