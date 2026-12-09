/** Readable names for proctoring event types (GET /dashboard/assessments → proctoring_flags[].event). */
const EVENT_LABELS: Record<string, string> = {
  tab_switch: "Switched tabs", window_blur: "Left the exam window", visibility_hidden: "Page hidden", back_navigation: "Back navigation",
  fullscreen_exit: "Exited full screen", page_reload: "Reloaded the page", page_close: "Closed the page", camera_lost: "Camera lost",
  microphone_lost: "Microphone lost", camera_restored: "Camera restored", microphone_restored: "Microphone restored",
  multiple_sessions: "Multiple sessions", copy_attempt: "Copy attempts", paste_attempt: "Paste attempts", cut_attempt: "Cut attempts",
  right_click: "Right-clicks", shortcut_blocked: "Blocked shortcuts", text_drag: "Text dragged", face_not_visible: "Face not visible",
  multiple_faces: "Multiple faces", camera_obstructed: "Camera obstructed", face_visibility_changed: "Face visibility changed",
  prolonged_absence: "Prolonged absence", audio_event: "Audio detected",
};

export function eventLabel(code: string) {
  if (EVENT_LABELS[code]) return EVENT_LABELS[code];
  const s = code.replace(/[_-]+/g, " ").trim();
  return s ? s[0].toUpperCase() + s.slice(1) : code;
}
