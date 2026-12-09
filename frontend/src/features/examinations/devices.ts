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

/** Message for the blocking overlay, or null when both devices are on. */
export function deviceProblemMessage(s: DeviceStatus): string | null {
  if (devicesOk(s)) return null;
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
