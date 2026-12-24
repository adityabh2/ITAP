/**
 * Pure helpers for the camera / microphone requirement of a proctored attempt (nothing here touches the DOM).
 *
 * A device counts as ON from its real track state only:
 *   camera      live + enabled + not muted (a muted video track delivers black frames)
 *   microphone  live + enabled
 * Sound level is never part of this: a quiet room is not a violation.
 */
export type TrackLike = { readyState: string; enabled: boolean; muted?: boolean };
export type StreamLike = { getVideoTracks(): TrackLike[]; getAudioTracks(): TrackLike[] };
export type DeviceStatus = { camera: boolean; microphone: boolean };

const live = (t?: TrackLike) => !!t && t.readyState === "live" && t.enabled;

export function deviceStatus(stream: StreamLike | null | undefined): DeviceStatus {
  const v = stream?.getVideoTracks()[0];
  const a = stream?.getAudioTracks()[0];
  return { camera: live(v) && !v!.muted, microphone: live(a) };
}

export const devicesOk = (s: DeviceStatus) => s.camera && s.microphone;

export const FROZEN_MS = 12_000;
export const MUTED_MS = 6_000;

/**
 * Two faults that a track does not report as "off": a picture that stopped changing (a stuck driver, or a still image
 * in place of the camera) and a microphone the system keeps muted. Both must last before they count.
 *
 * `frame` is a fingerprint of the current camera image, or null when it cannot be judged (tab hidden, no picture yet,
 * or a dark or covered lens, which has its own check). A real camera is never still to the last pixel, even in an empty room.
 */
export function createDeviceWatch() {
  let last: string | null = null;
  let stillSince = 0, mutedSince = 0;
  return {
    check(status: DeviceStatus, frame: string | null, micMuted: boolean, now: number): DeviceStatus & { frozen: boolean; muted: boolean } {
      if (!status.camera || frame === null) { last = null; stillSince = now; }
      else if (frame !== last) { last = frame; stillSince = now; }
      if (!micMuted) mutedSince = 0;
      else if (!mutedSince) mutedSince = now;
      const frozen = status.camera && last !== null && now - stillSince >= FROZEN_MS;
      const muted = status.microphone && mutedSince > 0 && now - mutedSince >= MUTED_MS;
      return { camera: status.camera && !frozen, microphone: status.microphone && !muted, frozen, muted };
    },
  };
}

/** Fingerprint of a small camera image; null for a dark or uniform one. */
export function frameFingerprint(data: Uint8ClampedArray): string | null {
  let sum = 0, sq = 0, hash = 2166136261;
  const n = data.length / 4;
  for (let i = 0; i < data.length; i += 4) {
    const y = (data[i] * 3 + data[i + 1] * 6 + data[i + 2]) / 10;
    sum += y; sq += y * y;
    for (let c = 0; c < 3; c++) hash = Math.imul(hash ^ data[i + c], 16777619);
  }
  const mean = sum / n;
  return mean < 18 || Math.sqrt(Math.max(0, sq / n - mean * mean)) < 6 ? null : String(hash >>> 0);
}

/** Message for the blocking overlay, or null when both devices are on. */
export function deviceProblemMessage(s: DeviceStatus & { frozen?: boolean; muted?: boolean }): string | null {
  if (devicesOk(s)) return null;
  if (s.frozen && s.microphone) return "Your camera picture is frozen. Reconnect the camera to continue; the clock keeps running.";
  if (s.muted && s.camera) return "Your microphone is muted by your computer or headset. Unmute it to continue; the clock keeps running.";
  const what = !s.camera && !s.microphone ? "camera and microphone" : !s.camera ? "camera" : "microphone";
  return `Your ${what} stopped. Reconnect ${!s.camera && !s.microphone ? "them" : "it"} to continue; the clock keeps running.`;
}

/**
 * Which recovery / loss events a state change calls for. Only devices whose state actually changed are reported, so
 * reconnecting one device never announces the other.
 */
export function deviceTransitions(prev: DeviceStatus, next: DeviceStatus): string[] {
  const out: string[] = [];
  if (prev.camera !== next.camera) out.push(next.camera ? "camera_restored" : "camera_lost");
  if (prev.microphone !== next.microphone) out.push(next.microphone ? "microphone_restored" : "microphone_lost");
  return out;
}

/** The server refuses answer saves with 423 + code "devices_required" while it believes a device is lost. */
export function isDevicesRequired(e: unknown): boolean {
  const x = e as { status?: unknown; code?: unknown } | null;
  return !!x && x.status === 423 && (x.code === "devices_required" || x.code === undefined);
}

/**
 * Asks for fullscreen but never waits for it longer than `ms`: some browsers leave the request unanswered, and Start
 * would then hang. The examination itself still insists on fullscreen before it shows a question.
 */
export function askFullscreen(el: Pick<Element, "requestFullscreen"> = document.documentElement, ms = 3000): Promise<void> {
  const asked = Promise.resolve().then(() => el.requestFullscreen()).catch(() => {});
  return Promise.race([asked, new Promise<void>((done) => setTimeout(done, ms))]);
}
