/**
 * Which proctoring events count as incidents that need a reviewer decision.
 *
 * The event log also holds informational rows: recoveries (tab_visible, camera_restored…), low-severity events that
 * were only logged (network_lost, page_reload, right_click…) and camera/microphone losses restored within the grace
 * period. Those belong in the attempt timeline, not in the "awaiting a decision" list.
 *
 * Rule: severity medium/high, or an action stronger than "logged". The row's own `severity` is used when the API
 * sends it; otherwise it is derived from the event type (mirrors VIOLATIONS / RECOVERIES in
 * backend/app/modules/proctoring/service.py).
 */
export type IncidentRow = { event_type?: string | null; severity?: string | null; action_taken?: string | null };

const RECOVERY_EVENTS = new Set(["tab_visible", "window_focus", "fullscreen_enter", "camera_restored", "microphone_restored", "network_restored"]);

const SEVERITY_BY_EVENT: Record<string, "low" | "medium" | "high"> = {
  tab_switch: "medium", tab_hidden: "medium", visibility_hidden: "medium", window_blur: "low", fullscreen_exit: "medium",
  camera_lost: "high", microphone_lost: "high", network_lost: "low", permission_revoked: "high", page_reload: "low",
  page_close: "low", back_navigation: "low", multiple_sessions: "high", copy_attempt: "low", paste_attempt: "low",
  cut_attempt: "low", right_click: "low", shortcut_blocked: "low", text_drag: "low", face_not_visible: "medium",
  multiple_faces: "high", camera_obstructed: "medium", face_visibility_changed: "low", prolonged_absence: "medium",
  audio_event: "low",
};

/** Actions that mean "nothing was done": recorded only, or a device loss still/ended inside its grace period. */
const PASSIVE_ACTIONS = new Set(["", "log", "logged", "none", "grace", "within_grace"]);
/** A loss restored within the grace period is explicitly not a violation, whatever its nominal severity. */
const EXCUSED_ACTIONS = new Set(["within_grace"]);

export function isReviewableIncident(row: IncidentRow): boolean {
  const type = row.event_type ?? "";
  const action = (row.action_taken ?? "").toLowerCase();
  if (RECOVERY_EVENTS.has(type) || EXCUSED_ACTIONS.has(action)) return false;
  const severity = (row.severity ?? SEVERITY_BY_EVENT[type] ?? "").toLowerCase();
  if (severity === "info") return false;
  return severity === "medium" || severity === "high" || !PASSIVE_ACTIONS.has(action);
}

export const reviewableIncidents = <T extends IncidentRow>(rows: T[] | null | undefined): T[] => (rows ?? []).filter(isReviewableIncident);
