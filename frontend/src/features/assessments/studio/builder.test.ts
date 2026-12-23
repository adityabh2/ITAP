import { describe, expect, it } from "vitest";
import { fresh, withQuestionMode, withTemplate } from "./ExamBuilder";
import { proctoredSecurity, type Template } from "./api";

const security = { require_camera: false, require_microphone: false, require_fullscreen: false, block_copy_paste: false, block_right_click: false, snapshots: false,
  manual_review: false, grace_seconds: 30, tab_switch: "warn_only" };
const tpl = (p: Partial<Template> = {}) => ({ key: "custom", version: 1, name: "Custom", kind: "skill", questions: 20, duration_minutes: 30, pass_percentage: 60, mode: "normal", max_attempts: 1,
  mix_shares: { easy: 0.3, medium: 0.5, hard: 0.2 }, qtypes: [], unique_papers: true, window_hours: 24, skill_ids: [], security, level: "intermediate", allow_repeats: false, ...p }) as unknown as Template;
const hours = (a: string, b: string) => (new Date(b).getTime() - new Date(a).getTime()) / 3600_000;

describe("a new examination", () => {
  it("is normal, gives every person a paper of their own and takes the questions from their topics", () => {
    const d = fresh(tpl());
    expect([d.cfg.mode, d.cfg.unique_papers, d.personal_topics]).toEqual(["normal", true, true]);
  });
  it("uses the skills a template or a module names", () => {
    expect(fresh(tpl({ skill_ids: [4] })).personal_topics).toBe(false);
    expect(fresh(tpl(), true).personal_topics).toBe(false);
  });
});

describe("changing the template", () => {
  it("replaces its settings and the closing time, and keeps the name, the people and the opening time", () => {
    const d = { ...fresh(tpl()), name: "June", user_ids: [3], levelTouched: true };
    const n = withTemplate(d, tpl({ key: "weekly", questions: 10, window_hours: 48, skill_ids: [7] }));
    expect([n.name, n.user_ids, n.opens_at]).toEqual(["June", [3], d.opens_at]);
    expect([n.cfg.questions, hours(n.opens_at, n.closes_at), n.skill_ids, n.personal_topics, n.levelTouched]).toEqual([10, 48, [7], false, false]);
  });
  it("leaves hand-picked questions shared", () => {
    const n = withTemplate(withQuestionMode(fresh(tpl()), "manual"), tpl({ key: "monthly" }));
    expect([n.question_mode, n.cfg.unique_papers]).toEqual(["manual", false]);
  });
});

describe("how questions are chosen", () => {
  it("restores personal papers when going back from choosing by hand", () => {
    const manual = withQuestionMode(fresh(tpl()), "manual", tpl());
    expect([manual.personal_topics, manual.cfg.unique_papers]).toEqual([false, false]);
    const back = withQuestionMode(manual, "auto", tpl());
    expect([back.personal_topics, back.cfg.unique_papers]).toEqual([true, true]);
  });
});

it("Proctored switches every check on, warns twice and ends on the third time", () => {
  expect(proctoredSecurity(security as any)).toEqual({ require_camera: true, require_microphone: true, snapshots: true, require_fullscreen: true, block_copy_paste: true,
    block_right_click: true, manual_review: true, tab_switch: "end_third", grace_seconds: 30 });
});
