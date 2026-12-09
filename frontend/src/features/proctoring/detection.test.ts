import { describe, expect, it } from "vitest";
import {
  SustainedCondition, VISION_COOLDOWN_MS, bandPowerDb, createVisionDebouncer, createVoiceDetector, visionCounts, type VisionSample,
} from "./detection";

const sample = (t: number, p: Partial<VisionSample> = {}): VisionSample => ({ t, faces: [0.9], persons: [0.8], phones: [], ...p });

/** Feed one sample per second from t0 for `secs` seconds; returns all findings. */
function run(feed: (s: VisionSample) => { type: string }[], secs: number, p: Partial<VisionSample>, t0 = 0) {
  const out: { type: string; t: number }[] = [];
  for (let i = 0; i <= secs; i++) for (const f of feed(sample(t0 + i * 1000, p))) out.push({ ...f, t: t0 + i * 1000 });
  return out;
}

describe("SustainedCondition", () => {
  it("fires only after the condition held for the sustain time", () => {
    const c = new SustainedCondition(3000, 30_000);
    expect(c.update(0, true, 0.8)).toBeNull();
    expect(c.update(2000, true, 0.8)).toBeNull();
    expect(c.update(3000, true, 0.6)).toEqual({ durationMs: 3000, confidence: 0.73 });
  });
  it("tolerates one missed sample but resets after two", () => {
    const c = new SustainedCondition(3000, 30_000);
    c.update(0, true); c.update(1000, false); // one miss: still running
    expect(c.update(3000, true)).not.toBeNull();
    const d = new SustainedCondition(3000, 30_000);
    d.update(0, true); d.update(1000, false); d.update(2000, false); // two misses: reset
    expect(d.update(3000, true)).toBeNull();
    expect(d.update(6000, true)).not.toBeNull();
  });
  it("fires at most once per cooldown while the condition continues", () => {
    const c = new SustainedCondition(2000, 30_000);
    const fired = [];
    for (let t = 0; t <= 65_000; t += 1000) if (c.update(t, true, 0.9)) fired.push(t);
    expect(fired).toEqual([2000, 32_000, 62_000]);
  });
});

describe("vision debouncer", () => {
  it("one face and one person never raise anything", () => {
    expect(run(createVisionDebouncer(), 120, {})).toEqual([]);
  });
  it("two faces for 3 s raise multiple_faces once per 30 s", () => {
    const f = run(createVisionDebouncer(), 40, { faces: [0.95, 0.8] });
    expect(f.map((x) => [x.type, x.t])).toEqual([["multiple_faces", 3000], ["multiple_faces", 33_000]]);
  });
  it("two faces for only 2 s raise nothing", () => {
    const feed = createVisionDebouncer();
    expect(run(feed, 2, { faces: [0.9, 0.9] })).toEqual([]);
    expect(run(feed, 10, {}, 3000)).toEqual([]);
  });
  it("a weak second face below the threshold does not count", () => {
    expect(run(createVisionDebouncer(), 10, { faces: [0.9, 0.4] })).toEqual([]);
  });
  it("two people raise multiple_people with the second person's confidence", () => {
    const feed = createVisionDebouncer();
    const out: any[] = [];
    for (let i = 0; i <= 3; i++) out.push(...feed(sample(i * 1000, { persons: [0.9, 0.7] })));
    expect(out).toHaveLength(1);
    expect(out[0]).toMatchObject({ type: "multiple_people", confidence: 0.7, durationMs: 3000 });
    expect(out[0].explanation).toContain("2 people");
  });
  it("a phone with good confidence for 2 s raises phone_detected; a low score never does", () => {
    const f = run(createVisionDebouncer(), 2, { phones: [0.72] });
    expect(f.map((x) => [x.type, x.t])).toEqual([["phone_detected", 2000]]);
    expect(run(createVisionDebouncer(), 20, { phones: [0.35] })).toEqual([]);
  });
  it("counts only above-threshold detections for the live indicators", () => {
    expect(visionCounts(sample(0, { faces: [0.9, 0.3], persons: [0.6, 0.2], phones: [0.49] }))).toEqual({ faces: 1, persons: 1, phone: false });
  });
  it("cooldown constant is about 30 s", () => expect(VISION_COOLDOWN_MS).toBe(30_000));
});

// ---------------------------------------------------------------- voice

const SR = 48_000;
const FFT = 2048;
const BINS = FFT / 2;
const binHz = SR / FFT;
/** Synthetic AnalyserNode spectrum (dBFS per bin): a flat floor plus optional energy across a frequency range. */
function spectrum(floorDb: number, extra?: { lo: number; hi: number; db: number }) {
  const s = new Float32Array(BINS).fill(floorDb);
  if (extra) for (let i = 0; i < BINS; i++) if (i * binHz >= extra.lo && i * binHz <= extra.hi) s[i] = extra.db;
  return s;
}
const QUIET = spectrum(-100);
const SPEECH = spectrum(-100, { lo: 200, hi: 3000, db: -55 });
const HUM = spectrum(-100, { lo: 40, hi: 120, db: -40 }); // mains hum: loud but outside the voice band
const HISS = spectrum(-62); // broadband noise: no voice-band concentration

function feedVoice(frames: Float32Array[], stepMs = 100) {
  const det = createVoiceDetector();
  const findings: { t: number; durationMs: number; explanation: string }[] = [];
  let speaking = 0;
  frames.forEach((f, i) => {
    const t = i * stepMs;
    const { band, total } = bandPowerDb(f, SR, FFT);
    const r = det.push(t, band, total);
    if (r.speaking) speaking++;
    if (r.finding) findings.push({ t, durationMs: r.finding.durationMs, explanation: r.finding.explanation });
  });
  return { findings, speaking };
}
const repeat = (f: Float32Array, n: number) => Array.from({ length: n }, () => f);

describe("voice-band power", () => {
  it("puts speech energy in the band and hum outside it", () => {
    const s = bandPowerDb(SPEECH, SR, FFT);
    expect(s.band).toBeGreaterThan(-45);
    expect(s.total - s.band).toBeLessThan(0.5);
    const h = bandPowerDb(HUM, SR, FFT);
    expect(h.band).toBeLessThan(-70);
  });
});

describe("voice detector", () => {
  it("never flags silence", () => {
    expect(feedVoice(repeat(QUIET, 1200)).findings).toEqual([]); // 2 minutes
  });
  it("never flags steady background noise (hum, hiss)", () => {
    expect(feedVoice(repeat(HUM, 600)).findings).toEqual([]);
    expect(feedVoice([...repeat(QUIET, 30), ...repeat(HISS, 600)]).findings).toEqual([]);
  });
  it("flags speech that persists 4 s, with its duration and the caveat about whose voice", () => {
    const { findings } = feedVoice([...repeat(QUIET, 30), ...repeat(SPEECH, 60), ...repeat(QUIET, 30)]);
    expect(findings).toHaveLength(1);
    expect(findings[0].durationMs).toBeGreaterThanOrEqual(4000);
    expect(findings[0].explanation).toMatch(/^Speech detected near the candidate for \d+ s\./);
    expect(findings[0].explanation).toContain("cannot tell whose voice");
  });
  it("does not flag a short remark (under 4 s)", () => {
    expect(feedVoice([...repeat(QUIET, 30), ...repeat(SPEECH, 30), ...repeat(QUIET, 100)]).findings).toEqual([]);
  });
  it("treats syllable gaps as one stretch of speech", () => {
    // 300 ms on / 200 ms off for 6 s
    const talk = Array.from({ length: 60 }, (_, i) => (i % 5 < 3 ? SPEECH : QUIET));
    expect(feedVoice([...repeat(QUIET, 30), ...talk]).findings).toHaveLength(1);
  });
  it("flags at most once per ~45 s during continuous talking", () => {
    const { findings } = feedVoice([...repeat(QUIET, 30), ...repeat(SPEECH, 900)]); // 90 s of talking
    expect(findings.length).toBeGreaterThanOrEqual(1);
    expect(findings.length).toBeLessThanOrEqual(2);
    if (findings.length === 2) expect(findings[1].t - findings[0].t).toBeGreaterThanOrEqual(45_000);
  });
});
