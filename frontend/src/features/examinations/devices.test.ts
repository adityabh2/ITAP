import { describe, expect, it } from "vitest";
import { askFullscreen, createDeviceWatch, FROZEN_MS, frameFingerprint, MUTED_MS, deviceProblemMessage, deviceStatus, deviceTransitions, devicesOk, isDevicesRequired, type TrackLike } from "./devices";

const stream = (video: TrackLike[], audio: TrackLike[]) => ({ getVideoTracks: () => video, getAudioTracks: () => audio });
const on: TrackLike = { readyState: "live", enabled: true, muted: false };

describe("deviceStatus", () => {
  it("is on only for live, enabled tracks (camera also unmuted)", () => {
    expect(deviceStatus(stream([on], [on]))).toEqual({ camera: true, microphone: true });
    expect(deviceStatus(stream([{ ...on, muted: true }], [on]))).toEqual({ camera: false, microphone: true });
    expect(deviceStatus(stream([{ ...on, readyState: "ended" }], [on]))).toEqual({ camera: false, microphone: true });
    expect(deviceStatus(stream([on], [{ ...on, enabled: false }]))).toEqual({ camera: true, microphone: false });
  });
  it("does not treat a muted (silent) microphone track as off", () => {
    expect(deviceStatus(stream([on], [{ ...on, muted: true }])).microphone).toBe(true);
  });
  it("reports both off without a stream or without tracks", () => {
    expect(deviceStatus(null)).toEqual({ camera: false, microphone: false });
    expect(deviceStatus(stream([], []))).toEqual({ camera: false, microphone: false });
  });
});

describe("deviceProblemMessage", () => {
  it("names the device that is off", () => {
    expect(deviceProblemMessage({ camera: true, microphone: true })).toBeNull();
    expect(deviceProblemMessage({ camera: false, microphone: true })).toMatch(/^Your camera stopped/);
    expect(deviceProblemMessage({ camera: true, microphone: false })).toMatch(/^Your microphone stopped/);
    expect(deviceProblemMessage({ camera: false, microphone: false })).toMatch(/camera and microphone stopped/);
    expect(devicesOk({ camera: true, microphone: false })).toBe(false);
  });
});

describe("deviceTransitions", () => {
  it("reports only the device whose state changed", () => {
    expect(deviceTransitions({ camera: false, microphone: true }, { camera: true, microphone: true })).toEqual(["camera_restored"]);
    expect(deviceTransitions({ camera: true, microphone: true }, { camera: true, microphone: false })).toEqual(["microphone_lost"]);
    expect(deviceTransitions({ camera: false, microphone: false }, { camera: true, microphone: true })).toEqual(["camera_restored", "microphone_restored"]);
    expect(deviceTransitions({ camera: true, microphone: true }, { camera: true, microphone: true })).toEqual([]);
  });
});

describe("isDevicesRequired", () => {
  it("matches the 423 devices_required refusal only", () => {
    expect(isDevicesRequired({ status: 423, code: "devices_required" })).toBe(true);
    expect(isDevicesRequired({ status: 423 })).toBe(true);
    expect(isDevicesRequired({ status: 423, code: "something_else" })).toBe(false);
    expect(isDevicesRequired({ status: 409, code: "devices_required" })).toBe(false);
    expect(isDevicesRequired(new Error("x"))).toBe(false);
  });
});

describe("createDeviceWatch", () => {
  const ON = { camera: true, microphone: true };
  it("reports a frozen picture only after it lasts, and clears it when the picture moves", () => {
    const w = createDeviceWatch();
    expect(w.check(ON, "a", false, 0).camera).toBe(true);
    expect(w.check(ON, "a", false, FROZEN_MS - 1).frozen).toBe(false);
    const stuck = w.check(ON, "a", false, FROZEN_MS);
    expect(stuck).toMatchObject({ camera: false, microphone: true, frozen: true });
    expect(deviceProblemMessage(stuck)).toMatch(/frozen/);
    expect(w.check(ON, "b", false, FROZEN_MS + 2000)).toMatchObject({ camera: true, frozen: false });
  });
  it("does not count time while the picture cannot be judged", () => {
    const w = createDeviceWatch();
    w.check(ON, "a", false, 0);
    w.check(ON, null, false, 5000);
    expect(w.check(ON, "a", false, FROZEN_MS + 1000).frozen).toBe(false);
  });
  it("counts a microphone as off only when it stays muted", () => {
    const w = createDeviceWatch();
    w.check(ON, "a", true, 1000);
    expect(w.check(ON, "b", true, 1000 + MUTED_MS - 1).microphone).toBe(true);
    expect(w.check(ON, "c", true, 1000 + MUTED_MS)).toMatchObject({ microphone: false, muted: true, camera: true });
    expect(w.check(ON, "d", false, 9000).microphone).toBe(true);
  });
});

describe("frameFingerprint", () => {
  const img = (f: (i: number) => number) => new Uint8ClampedArray(Array.from({ length: 64 }, (_, i) => [f(i), f(i), f(i), 255]).flat());
  it("differs when one pixel differs and ignores a covered lens", () => {
    const a = img((i) => (i * 37) % 255);
    const b = img((i) => (i === 5 ? 9 : (i * 37) % 255));
    expect(frameFingerprint(a)).toBe(frameFingerprint(a.slice()));
    expect(frameFingerprint(a)).not.toBe(frameFingerprint(b));
    expect(frameFingerprint(img(() => 0))).toBeNull();
  });
});

describe("asking for fullscreen", () => {
  it("goes on when the browser never answers, refuses, or cannot do it", async () => {
    await askFullscreen({ requestFullscreen: () => new Promise<void>(() => {}) }, 20);
    await askFullscreen({ requestFullscreen: () => Promise.reject(new Error("no")) }, 60_000);
    await askFullscreen({} as Element, 60_000);
  });
});
