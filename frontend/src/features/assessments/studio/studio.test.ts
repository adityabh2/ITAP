// @vitest-environment jsdom
import { beforeEach, describe, expect, it } from "vitest";
import { cfgBody, difficultyOf, levelMix, levelOfMix, mixCounts, suggestLevel, toCfg, type Template } from "./api";
import { clearLocalDraft, readLocalDraft, writeLocalDraft, type BuilderDraft } from "./draft";

const tpl = {
  key: "weekly_knowledge", questions: 10, duration_minutes: 15, pass_percentage: 60, mode: "normal", max_attempts: 1,
  result_policy: "immediate", show_correct_answers: true, mix_shares: { easy: 0.4, medium: 0.4, hard: 0.2 }, qtypes: [],
  negative_marking: false, shuffle_questions: true, shuffle_options: true, navigation: "free", multi_select: "exact",
  instructions: "", unique_papers: true, window_hours: 48, skill_ids: [3], level: "intermediate", allow_repeats: false, best_for: "",
  security: { require_camera: false, require_microphone: false, require_fullscreen: false, block_copy_paste: true,
    block_right_click: true, tab_switch: "warn_only", snapshots: false, manual_review: false, grace_seconds: 30 },
} as unknown as Template;

describe("exam studio config helpers", () => {
  it("splits questions by the difficulty mix like the server", () => {
    expect(mixCounts(tpl)).toEqual({ easy: 4, medium: 4, hard: 2 });
    expect(mixCounts({ questions: 5, mix_shares: { easy: 0.3, medium: 0.5, hard: 0.2 } })).toEqual({ easy: 1, medium: 3, hard: 1 });
    expect(mixCounts({ questions: 3, mix_shares: { easy: 0.3, medium: 0.5, hard: 0.2 } })).toEqual({ easy: 1, medium: 1, hard: 1 });
  });
  it("labels the overall difficulty", () => {
    expect(difficultyOf({ easy: 0.5, medium: 0.4, hard: 0.1 })).toBe("Easy");
    expect(difficultyOf({ easy: 0.3, medium: 0.5, hard: 0.2 })).toBe("Balanced");
    expect(difficultyOf({ easy: 0.1, medium: 0.5, hard: 0.4 })).toBe("Challenging");
  });
  it("copies a template so edits never touch the cached template", () => {
    const c = toCfg(tpl);
    c.security.require_camera = true;
    c.skill_ids.push(9);
    expect(tpl.security.require_camera).toBe(false);
    expect(tpl.skill_ids).toEqual([3]);
  });
  it("sends the mix under the API's field name", () => {
    const body = cfgBody(toCfg(tpl)) as Record<string, unknown>;
    expect(body.mix).toEqual({ easy: 0.4, medium: 0.4, hard: 0.2 });
    expect(body).not.toHaveProperty("mix_shares");
  });
});

describe("exam level", () => {
  it("maps each level to its difficulty mix", () => {
    expect(levelMix("foundation")).toEqual({ easy: 0.6, medium: 0.3, hard: 0.1 });
    expect(levelMix("advanced")).toEqual({ easy: 0.15, medium: 0.45, hard: 0.4 });
    expect(levelMix("expert")).toEqual({ easy: 0.05, medium: 0.35, hard: 0.6 });
  });
  it("recognises a level's mix and calls anything else a custom mix", () => {
    expect(levelOfMix({ easy: 0.3, medium: 0.5, hard: 0.2 })).toBe("intermediate");
    expect(levelOfMix({ easy: 0.35, medium: 0.45, hard: 0.2 })).toBeNull();
  });
  it("never overwrites a level the administrator chose", () => {
    expect(suggestLevel({ level: "expert", touched: true }, "foundation")).toBe("expert");
    expect(suggestLevel({ level: "expert", touched: false }, "foundation")).toBe("foundation");
    expect(suggestLevel({ level: "expert", touched: false }, null)).toBe("expert");
  });
  it("sends the level and repeats setting with the config", () => {
    const body = cfgBody({ ...toCfg(tpl), level: "advanced", allow_repeats: true }) as Record<string, unknown>;
    expect(body.level).toBe("advanced");
    expect(body.allow_repeats).toBe(true);
  });
});

describe("builder draft autosave", () => {
  beforeEach(() => clearLocalDraft());
  it("round-trips a draft and clears it", () => {
    const d = { v: 1, steps: 5, template: "custom", templateVersion: 1, step: 1, name: "Q1 check", kind: "skill", module_ids: [], skill_ids: [1],
      department_ids: [2], designation_ids: [], user_ids: [], cfg: toCfg(tpl), publish_mode: "now", opens_at: "", closes_at: "",
      recurrence: "once", recurrence_until: "", reminders: [60], savedAt: "2026-12-04T10:00:00Z" } satisfies BuilderDraft;
    writeLocalDraft(d);
    expect(readLocalDraft()).toEqual(d);
    clearLocalDraft();
    expect(readLocalDraft()).toBeNull();
  });
  it("ignores a corrupt or old-format draft", () => {
    localStorage.setItem("itap.examStudio.draft.v1", "{not json");
    expect(readLocalDraft()).toBeNull();
    localStorage.setItem("itap.examStudio.draft.v1", JSON.stringify({ v: 0 }));
    expect(readLocalDraft()).toBeNull();
  });
});

describe("generate prefill", () => {
  it("splits a shortfall over difficulties by the level's mix, keeping the total", async () => {
    const { splitByMix } = await import("./GenerateQuestions");
    expect(splitByMix(8, levelMix("intermediate"))).toEqual({ easy: 2, medium: 4, hard: 2 });
    expect(splitByMix(7, levelMix("foundation"))).toEqual({ easy: 4, medium: 2, hard: 1 });
    for (const n of [1, 5, 13, 50]) {
      const s = splitByMix(n, levelMix("expert"));
      expect(s.easy + s.medium + s.hard).toBe(n);
    }
  }, 20_000);  // the first import of the component can take several seconds on a busy machine
});

describe("drafts saved before exam levels", () => {
  beforeEach(() => clearLocalDraft());
  it("gets a level from its mix, and a moved mix counts as the admin's choice", () => {
    const cfg = { ...toCfg(tpl), mix_shares: { easy: 0.6, medium: 0.3, hard: 0.1 } } as any;
    delete cfg.level; delete cfg.allow_repeats;
    localStorage.setItem("itap.examStudio.draft.v1", JSON.stringify({ v: 1, cfg, step: 1 }));
    const d = readLocalDraft()!;
    expect(d.cfg.level).toBe("foundation");
    expect(d.cfg.allow_repeats).toBe(false);
    expect(d.levelTouched).toBe(false);
    localStorage.setItem("itap.examStudio.draft.v1", JSON.stringify({ v: 1, cfg: { ...cfg, mix_shares: { easy: 0.5, medium: 0.25, hard: 0.25 } }, step: 1 }));
    const m = readLocalDraft()!;
    expect(m.cfg.level).toBe("intermediate");
    expect(m.levelTouched).toBe(true);
  });
});
