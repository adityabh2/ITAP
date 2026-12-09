/**
 * Pure decision logic for the proctoring indicators (no browser APIs, no model code), so the thresholds and debouncing
 * can be unit-tested with synthetic samples.
 *
 * Every finding is an indicator for a human reviewer, never proof: the backend stores it as an "ai" flag that never
 * counts towards warnings or auto-submit.
 */

export type IndicatorType = "multiple_faces" | "multiple_people" | "phone_detected" | "voice_detected";

export type Finding = {
  type: IndicatorType;
  /** 0..1 */
  confidence: number;
  explanation: string;
  durationMs: number;
  details: Record<string, unknown>;
};

/** One camera frame's detections: the score of each face / person / phone found above the model's base threshold. */
export type VisionSample = { t: number; faces: number[]; persons: number[]; phones: number[] };

/** Thresholds. Persistence is wall-clock time between the first and the latest qualifying sample. */
export const VISION_RULES = {
  multiple_faces: { minCount: 2, minScore: 0.6, sustainMs: 3000 },
  multiple_people: { minCount: 2, minScore: 0.5, sustainMs: 3000 },
  phone_detected: { minCount: 1, minScore: 0.5, sustainMs: 2000 },
} as const;
/** At most one event per type in this period while a condition continues. */
export const VISION_COOLDOWN_MS = 30_000;
export const VOICE_COOLDOWN_MS = 45_000;
/** One sample without the condition (a blink of the detector) does not reset it; two in a row do. */
export const MAX_MISSES = 1;

const round2 = (v: number) => Math.round(v * 100) / 100;
const secs = (ms: number) => Math.max(1, Math.round(ms / 1000));

/**
 * A condition that must hold for `sustainMs` before it fires, then fires at most once per `cooldownMs` while it keeps
 * holding (and also not sooner than that after it restarts).
 */
export class SustainedCondition {
  private since: number | null = null;
  private misses = 0;
  private lastFired = -Infinity;
  private scores: number[] = [];
  constructor(private sustainMs: number, private cooldownMs: number, private maxMisses = MAX_MISSES) {}

  /** Returns the finding data when the condition fires on this sample, otherwise null. */
  update(t: number, active: boolean, score = 0): { durationMs: number; confidence: number } | null {
    if (!active) {
      if (this.since !== null && ++this.misses > this.maxMisses) this.reset();
      return null;
    }
    this.misses = 0;
    if (this.since === null) this.since = t;
    this.scores.push(score);
    if (this.scores.length > 30) this.scores.shift();
    const durationMs = t - this.since;
    if (durationMs < this.sustainMs || t - this.lastFired < this.cooldownMs) return null;
    this.lastFired = t;
    const confidence = this.scores.reduce((a, b) => a + b, 0) / this.scores.length;
    return { durationMs, confidence: round2(Math.min(0.99, confidence)) };
  }

  get active() { return this.since !== null; }

  reset() {
    this.since = null;
    this.misses = 0;
    this.scores = [];
  }
}

/** n-th highest score (1-based), or 0. With n = 2 it is "how sure are we that there is a second one". */
function nth(scores: number[], n: number) {
  return [...scores].sort((a, b) => b - a)[n - 1] ?? 0;
}

/** Live counts for the self-view indicators (only scores above each rule's threshold count). */
export function visionCounts(s: VisionSample) {
  return {
    faces: s.faces.filter((x) => x >= VISION_RULES.multiple_faces.minScore).length,
    persons: s.persons.filter((x) => x >= VISION_RULES.multiple_people.minScore).length,
    phone: s.phones.some((x) => x >= VISION_RULES.phone_detected.minScore),
  };
}

/** Feeds camera samples through the three debounced rules and returns the findings to report for this sample. */
export function createVisionDebouncer(cooldownMs = VISION_COOLDOWN_MS) {
  const conds = {
    multiple_faces: new SustainedCondition(VISION_RULES.multiple_faces.sustainMs, cooldownMs),
    multiple_people: new SustainedCondition(VISION_RULES.multiple_people.sustainMs, cooldownMs),
    phone_detected: new SustainedCondition(VISION_RULES.phone_detected.sustainMs, cooldownMs),
  };
  return (s: VisionSample): Finding[] => {
    const c = visionCounts(s);
    const out: Finding[] = [];
    const faces = conds.multiple_faces.update(s.t, c.faces >= 2, nth(s.faces, 2));
    if (faces) out.push({ type: "multiple_faces", ...faces, details: { faces: c.faces },
      explanation: `${c.faces} faces visible in the camera for ${secs(faces.durationMs)} s.` });
    const people = conds.multiple_people.update(s.t, c.persons >= 2, nth(s.persons, 2));
    if (people) out.push({ type: "multiple_people", ...people, details: { persons: c.persons },
      explanation: `${c.persons} people detected in the camera for ${secs(people.durationMs)} s.` });
    const phone = conds.phone_detected.update(s.t, c.phone, nth(s.phones, 1));
    if (phone) out.push({ type: "phone_detected", ...phone, details: { detector_score: round2(nth(s.phones, 1)) },
      explanation: `A mobile phone appears in the camera for ${secs(phone.durationMs)} s (detector score ${nth(s.phones, 1).toFixed(2)}).` });
    return out;
  };
}

// ---------------------------------------------------------------- voice (microphone, no model)

export const VOICE_BAND_HZ = [300, 3400] as const;

/**
 * Power in the voice band and in the whole spectrum, in dB, from an AnalyserNode's float frequency data (dBFS per bin,
 * bin i covers i * sampleRate / fftSize Hz).
 */
export function bandPowerDb(spectrumDb: ArrayLike<number>, sampleRate: number, fftSize: number,
  [lo, hi]: readonly [number, number] = VOICE_BAND_HZ): { band: number; total: number } {
  const binHz = sampleRate / fftSize;
  let band = 0;
  let total = 0;
  for (let i = 1; i < spectrumDb.length; i++) { // skip DC
    const db = spectrumDb[i];
    if (!Number.isFinite(db)) continue;
    const p = 10 ** (db / 10);
    total += p;
    const f = i * binHz;
    if (f >= lo && f <= hi) band += p;
  }
  const toDb = (p: number) => (p > 0 ? 10 * Math.log10(p) : -200);
  return { band: toDb(band), total: toDb(total) };
}

export const VOICE_RULES = {
  /** Voice-band power must exceed the running noise floor by this much. */
  marginDb: 12,
  /** ...and be at least this loud (summed band power, dBFS), so a near-silent room never counts. */
  minBandDb: -60,
  /** Share of the total power that lies in the voice band (speech concentrates there; hum and hiss do not). */
  minBandShare: 0.5,
  /** Speech with pauses shorter than this is one stretch. */
  maxGapMs: 800,
  /** A stretch must last this long... */
  sustainMs: 4000,
  /** ...with at least this share of its frames speech-like. */
  minActiveShare: 0.4,
  /** No decision before the noise floor has been observed this long. */
  warmupMs: 2000,
  /** Noise floor: follows drops at once, rises slowly (dB per second towards the current level, as a fraction). */
  floorRisePerSec: 0.04,
} as const;

/**
 * Speech-presence detector: voice-band energy against a running noise floor. Silence (or steady background noise)
 * never fires. It cannot tell whose voice it is.
 */
export function createVoiceDetector(cooldownMs = VOICE_COOLDOWN_MS) {
  let floor: number | null = null;
  let startedAt: number | null = null;
  let lastT: number | null = null;
  let segStart: number | null = null;
  let lastSpeech = 0;
  let frames = 0;
  let speechFrames = 0;
  let peakOverFloor = 0;
  let lastFired = -Infinity;

  return {
    /** Feed one frame; returns whether the frame is speech-like and a finding when sustained speech is confirmed. */
    push(t: number, bandDb: number, totalDb: number): { speaking: boolean; finding?: Finding } {
      if (startedAt === null) startedAt = t;
      const dt = lastT === null ? 0 : Math.max(0, (t - lastT) / 1000);
      lastT = t;
      if (floor === null) floor = bandDb;
      const share = 10 ** ((bandDb - totalDb) / 10);
      const speechLike = bandDb >= floor + VOICE_RULES.marginDb && bandDb >= VOICE_RULES.minBandDb && share >= VOICE_RULES.minBandShare;
      // Update the floor after the decision: down immediately, up slowly (so a few seconds of speech barely move it).
      floor = bandDb < floor ? bandDb : floor + (bandDb - floor) * Math.min(1, VOICE_RULES.floorRisePerSec * dt);
      if (t - startedAt < VOICE_RULES.warmupMs) return { speaking: false };

      if (segStart !== null && t - lastSpeech > VOICE_RULES.maxGapMs) segStart = null; // the stretch ended
      if (speechLike) {
        if (segStart === null) { segStart = t; frames = 0; speechFrames = 0; peakOverFloor = 0; }
        lastSpeech = t;
        speechFrames++;
        peakOverFloor = Math.max(peakOverFloor, bandDb - (floor ?? bandDb));
      }
      if (segStart !== null) frames++;
      const speaking = segStart !== null;
      if (segStart === null) return { speaking };
      const durationMs = lastSpeech - segStart;
      const activeShare = frames ? speechFrames / frames : 0;
      if (durationMs < VOICE_RULES.sustainMs || activeShare < VOICE_RULES.minActiveShare || t - lastFired < cooldownMs) return { speaking };
      lastFired = t;
      const confidence = round2(Math.min(0.9, 0.5 + activeShare * 0.3 + Math.min(0.1, durationMs / 100_000)));
      return {
        speaking,
        finding: {
          type: "voice_detected", confidence, durationMs,
          details: { active_share: round2(activeShare), level_over_floor_db: Math.round(peakOverFloor) },
          explanation: `Speech detected near the candidate for ${secs(durationMs)} s. The microphone cannot tell whose voice it is.`,
        },
      };
    },
  };
}

/** Short wording for the candidate's non-blocking notice. */
export const NOTICE: Record<IndicatorType, string> = {
  multiple_faces: "another face visible",
  multiple_people: "another person visible",
  phone_detected: "phone visible",
  voice_detected: "speech detected",
};
