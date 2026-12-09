import { describe, expect, it } from "vitest";
import { deviceProblemMessage, deviceStatus, deviceTransitions, devicesOk, isDevicesRequired, type TrackLike } from "./devices";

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
