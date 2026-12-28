/**
 * The builder's work-in-progress, kept in this browser (localStorage) after every change so nothing is lost on a
 * refresh, a closed tab or a slow network. It holds no secrets: names, ids, numbers and toggles only. Saving as a
 * draft on the server (the last step, "Save as draft") creates a real draft assessment instead.
 */
import { levelOfMix, type Cfg } from "./api";
import { fromThreeSteps } from "./steps";

export type BuilderDraft = {
  v: 1;
  template: string;
  templateVersion: number;
  step: number;
  /** 5 = saved by the five-step builder; absent on drafts from the three-step one. */
  steps?: 5;
  name: string;
  /** The campaign the examination belongs to. */
  exam_campaign_id?: number | null;
  kind: string;
  module_ids: number[];
  skill_ids: number[];
  department_ids: number[];
  designation_ids: number[];
  user_ids: number[];
  /** The whole organisation (the three lists above are then ignored). */
  all_employees?: boolean;
  /** People left out of an otherwise matching audience. */
  exclude_user_ids?: number[];
  /** Each person's questions come from their own topics (department, designation, My Expertise). */
  personal_topics?: boolean;
  cfg: Cfg;
  publish_mode: "now" | "schedule" | "draft";
  opens_at: string;
  closes_at: string;
  recurrence: "once" | "weekly" | "monthly_15_30";
  recurrence_until: string;
  reminders: number[];
  /** The admin picked a level or moved a difficulty slider: a designation suggestion no longer overwrites it. */
  levelTouched?: boolean;
  /** "manual" = the admin hand-picks the questions (everyone gets the same paper). */
  question_mode?: "auto" | "manual";
  question_ids?: number[];
  savedAt: string;
};

const KEY = "itap.examStudio.draft.v1";

export function readLocalDraft(): BuilderDraft | null {
  try {
    const raw = localStorage.getItem(KEY);
    if (!raw) return null;
    const d = JSON.parse(raw) as BuilderDraft;
    if (!(d && d.v === 1 && d.cfg)) return null;
    // Saved before exam levels existed: the level comes from the mix; a mix matching no level was set by hand.
    if (!d.cfg.level) {
      const lvl = d.cfg.mix_shares ? levelOfMix(d.cfg.mix_shares) : null;
      d.cfg.level = lvl ?? "intermediate";
      d.levelTouched = d.levelTouched ?? !lvl;
    }
    d.cfg.allow_repeats = !!d.cfg.allow_repeats;
    if (d.steps !== 5) { d.step = fromThreeSteps(d.step); d.steps = 5; }
    return d;
  } catch {
    return null;
  }
}

export function writeLocalDraft(d: BuilderDraft) {
  try { localStorage.setItem(KEY, JSON.stringify(d)); } catch { /* storage full or disabled: the builder still works */ }
}

export function clearLocalDraft() {
  try { localStorage.removeItem(KEY); } catch { /* ignore */ }
}
