/**
 * Pure helpers for the Security & Exam Integrity screens: status / severity presentation, policy validation and
 * URL-filter → API query building. No React here so the rules are unit-tested (helpers.test.ts).
 */
import { localInputToIso } from "@/utils";
import type { Classification, DeviceState, IncidentStatus, IntegrityPolicy, IntegrityStatus, Severity, Steps } from "./types";

// ---------------------------------------------------------------- Integrity status

export const INTEGRITY_STATUSES: IntegrityStatus[] = ["clean", "monitoring", "warning", "needs_review", "resolved"];

/** Label, description and colour classes for each integrity status. Unknown values fall back to a neutral chip. */
export const INTEGRITY_META: Record<IntegrityStatus, { label: string; description: string; cls: string; dot: string; hex: string }> = {
  clean: { label: "Clean", description: "No signal above information level", cls: "bg-emerald-50 text-emerald-700 ring-emerald-200", dot: "bg-emerald-500", hex: "#10b981" },
  monitoring: { label: "Monitoring", description: "In progress, no warnings yet", cls: "bg-sky-50 text-sky-700 ring-sky-200", dot: "bg-sky-500", hex: "#0ea5e9" },
  warning: { label: "Warning", description: "Warnings issued, no open review", cls: "bg-amber-50 text-amber-800 ring-amber-200", dot: "bg-amber-500", hex: "#f59e0b" },
  needs_review: { label: "Needs review", description: "Waiting for a human decision", cls: "bg-rose-50 text-rose-700 ring-rose-200", dot: "bg-rose-500", hex: "#f43f5e" },
  resolved: { label: "Resolved", description: "All signals classified by a reviewer", cls: "bg-indigo-50 text-indigo-700 ring-indigo-200", dot: "bg-indigo-500", hex: "#3157e0" },
};

export function integrityMeta(status: string | null | undefined) {
  if (status && status in INTEGRITY_META) return INTEGRITY_META[status as IntegrityStatus];
  return { label: status ? humanize(status) : "Unknown", description: "", cls: "bg-slate-100 text-slate-600 ring-slate-200", dot: "bg-slate-400", hex: "#94a3b8" };
}

// ---------------------------------------------------------------- Severity

export const SEVERITIES: Severity[] = ["info", "low", "medium", "high"];
/** info slate, low sky, medium amber, high rose. */
export const SEVERITY_META: Record<Severity, { label: string; cls: string; dot: string; hex: string }> = {
  info: { label: "Info", cls: "bg-slate-100 text-slate-700 ring-slate-200", dot: "bg-slate-400", hex: "#94a3b8" },
  low: { label: "Low", cls: "bg-sky-50 text-sky-700 ring-sky-200", dot: "bg-sky-500", hex: "#0ea5e9" },
  medium: { label: "Medium", cls: "bg-amber-50 text-amber-800 ring-amber-200", dot: "bg-amber-500", hex: "#f59e0b" },
  high: { label: "High", cls: "bg-rose-50 text-rose-700 ring-rose-200", dot: "bg-rose-500", hex: "#f43f5e" },
};
export function severityMeta(s: string | null | undefined) {
  return s && s in SEVERITY_META ? SEVERITY_META[s as Severity] : SEVERITY_META.info;
}

// ---------------------------------------------------------------- Incident status / classification

export const INCIDENT_STATUSES: IncidentStatus[] = ["pending", "false_positive", "technical_issue", "confirmed", "escalated"];
export const INCIDENT_STATUS_LABEL: Record<IncidentStatus, string> = {
  pending: "Pending review", false_positive: "False positive", technical_issue: "Technical issue", confirmed: "Confirmed", escalated: "Escalated",
};
export const INCIDENT_STATUS_CLS: Record<IncidentStatus, string> = {
  pending: "bg-amber-50 text-amber-800 ring-amber-200",
  false_positive: "bg-emerald-50 text-emerald-700 ring-emerald-200",
  technical_issue: "bg-sky-50 text-sky-700 ring-sky-200",
  confirmed: "bg-rose-50 text-rose-700 ring-rose-200",
  escalated: "bg-violet-50 text-violet-700 ring-violet-200",
};
export const CLASSIFICATIONS: { value: Classification; label: string; help: string }[] = [
  { value: "false_positive", label: "False positive", help: "The signal did not reflect misconduct." },
  { value: "technical_issue", label: "Technical issue", help: "Caused by a device, browser or network problem." },
  { value: "confirmed", label: "Confirmed", help: "Evidence supports a breach of exam rules. A note is required." },
  { value: "escalated", label: "Escalate", help: "Needs a decision above the reviewer. A note is required." },
];
/** The contract requires a note when confirming or escalating. */
export const noteRequired = (status: string) => status === "confirmed" || status === "escalated";

export function resolveError(status: string, note: string): string | null {
  if (!CLASSIFICATIONS.some((c) => c.value === status)) return "Choose a classification";
  if (noteRequired(status) && note.trim().length === 0) return "A note is required to confirm or escalate";
  return null;
}

/** Force-submit reason: 5–500 characters (contract). */
export function forceSubmitReasonError(reason: string): string | null {
  const n = reason.trim().length;
  if (n < 5) return "Give a reason of at least 5 characters";
  if (n > 500) return "Keep the reason under 500 characters";
  return null;
}

// ---------------------------------------------------------------- Devices / risk

export const DEVICE_META: Record<DeviceState, { label: string; cls: string }> = {
  on: { label: "On", cls: "bg-emerald-50 text-emerald-700 ring-emerald-200" },
  off: { label: "Off", cls: "bg-rose-50 text-rose-700 ring-rose-200" },
  grace: { label: "Grace", cls: "bg-amber-50 text-amber-800 ring-amber-200" },
  "n/a": { label: "n/a", cls: "bg-slate-50 text-slate-500 ring-slate-200" },
};
export const deviceMeta = (s: string | null | undefined) => DEVICE_META[(s ?? "n/a") as DeviceState] ?? DEVICE_META["n/a"];

/** Risk score 0–100 → bar colour band. The score only routes attempts to review; it never penalises on its own. */
export function riskBand(score: number | null | undefined, threshold = 70): "low" | "medium" | "high" {
  const v = Math.max(0, Math.min(100, score ?? 0));
  if (v >= threshold) return "high";
  if (v >= Math.round(threshold / 2)) return "medium";
  return "low";
}

// ---------------------------------------------------------------- Query building

const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;

/** Start of a YYYY-MM-DD day in the org time zone. */
export const dayStartIso = (d: string) => localInputToIso(`${d}T00:00`);
/** End of a YYYY-MM-DD day in the org time zone (inclusive, to the last millisecond of 23:59). */
export const dayEndIso = (d: string) => new Date(new Date(localInputToIso(`${d}T23:59`)).getTime() + 59_999).toISOString();

/**
 * URL list state → API query. Keeps only `keys` (plus page / page_size when present), drops empty values and turns
 * the `start` / `end` calendar dates into ISO instants covering whole days in the organisation's time zone.
 */
export function buildQuery(state: Record<string, string | number | null | undefined>, keys: readonly string[], opts: { paged?: boolean } = {}) {
  const out: Record<string, string | number> = {};
  const want = opts.paged ? [...keys, "page", "page_size"] : keys;
  for (const k of want) {
    const v = state[k];
    if (v === undefined || v === null || v === "") continue;
    if (k === "start" && typeof v === "string" && DATE_RE.test(v)) out.start = dayStartIso(v);
    else if (k === "end" && typeof v === "string" && DATE_RE.test(v)) out.end = dayEndIso(v);
    else out[k] = v;
  }
  return out;
}

/** Default reporting window: the last `days` days including today, as YYYY-MM-DD in local time. */
export function defaultRange(days = 30, now = new Date()) {
  const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  const from = new Date(now);
  from.setDate(from.getDate() - (days - 1));
  return { start: iso(from), end: iso(now) };
}

// ---------------------------------------------------------------- Integrity policy

export const INTERRUPTION_OPTIONS: { value: IntegrityPolicy["camera_interruption"]; label: string }[] = [
  { value: "log", label: "Log only" },
  { value: "warn", label: "Warn the candidate" },
  { value: "review", label: "Flag for review" },
  { value: "submit_after_grace", label: "Submit after the grace period" },
];

/** Events a snapshot can be captured for (browser, device and on-device AI signals). */
export const SNAPSHOT_EVENTS = [
  "tab_switch", "window_blur", "fullscreen_exit", "face_not_visible", "multiple_faces", "multiple_people", "phone_detected",
  "camera_obstructed", "prolonged_absence", "camera_lost", "copy_attempt", "paste_attempt",
];

export type PolicyErrors = Record<string, string>;

const isInt = (v: unknown): v is number => typeof v === "number" && Number.isInteger(v);

function stepErrors(prefix: string, s: Steps | undefined, errs: PolicyErrors) {
  if (!s) { errs[prefix] = "Required"; return; }
  if (!isInt(s.warn_after) || s.warn_after < 1) errs[`${prefix}.warn_after`] = "Whole number, at least 1";
  if (!isInt(s.final_warn_after) || s.final_warn_after < 1) errs[`${prefix}.final_warn_after`] = "Whole number, at least 1";
  else if (isInt(s.warn_after) && s.final_warn_after < s.warn_after) errs[`${prefix}.final_warn_after`] = "Must be at least the warning count";
  if (s.submit_after !== null && s.submit_after !== undefined) {
    if (!isInt(s.submit_after) || s.submit_after < 1) errs[`${prefix}.submit_after`] = "Whole number, at least 1, or leave empty";
    else if (isInt(s.final_warn_after) && s.submit_after < s.final_warn_after) errs[`${prefix}.submit_after`] = "Must be at least the final-warning count";
  }
}

const inRange = (v: unknown, lo: number, hi: number) => isInt(v) && v >= lo && v <= hi;

/** Client-side mirror of the server's IntegrityPolicy validation. Keys are dotted field paths. */
export function validatePolicy(p: IntegrityPolicy): PolicyErrors {
  const errs: PolicyErrors = {};
  if (p.mode !== "normal" && p.mode !== "proctored") errs.mode = "Choose normal or proctored";
  if (p.mode === "normal") {
    if (p.require_camera) errs.require_camera = "Normal mode never uses the camera";
    if (p.require_microphone) errs.require_microphone = "Normal mode never uses the microphone";
  }
  stepErrors("tab_switch", p.tab_switch, errs);
  stepErrors("focus_loss", p.focus_loss, errs);
  if (!inRange(p.grace_seconds?.camera, 5, 300)) errs["grace_seconds.camera"] = "Between 5 and 300 seconds";
  if (!inRange(p.grace_seconds?.microphone, 5, 300)) errs["grace_seconds.microphone"] = "Between 5 and 300 seconds";
  const acts = INTERRUPTION_OPTIONS.map((o) => o.value);
  if (!acts.includes(p.camera_interruption)) errs.camera_interruption = "Choose an action";
  if (!acts.includes(p.microphone_interruption)) errs.microphone_interruption = "Choose an action";
  if (p.snapshots?.enabled) {
    if (!inRange(p.snapshots.min_interval_seconds, 5, 600)) errs["snapshots.min_interval_seconds"] = "Between 5 and 600 seconds";
    if (!p.snapshots.on_events?.length) errs["snapshots.on_events"] = "Pick at least one event, or turn snapshots off";
  }
  if (!inRange(p.risk_review_threshold, 1, 100)) errs.risk_review_threshold = "Between 1 and 100";
  return errs;
}

/** Switching to normal mode clears the device requirements (the server never requests device checks then). */
export function withMode(p: IntegrityPolicy, mode: IntegrityPolicy["mode"]): IntegrityPolicy {
  if (mode === "normal") return { ...p, mode, require_camera: false, require_microphone: false };
  return { ...p, mode };
}

/** FastAPI 422 detail (`[{loc:["body","tab_switch","warn_after"], msg}]` or `{errors:{field:msg}}`) → field errors. */
export function serverFieldErrors(detail: unknown): PolicyErrors {
  const out: PolicyErrors = {};
  if (Array.isArray(detail)) {
    for (const d of detail as { loc?: (string | number)[]; msg?: string }[]) {
      if (!d?.loc) continue;
      const path = d.loc.filter((x) => x !== "body").join(".");
      if (path) out[path] = d.msg ?? "Invalid value";
    }
  } else if (detail && typeof detail === "object") {
    const e = (detail as { errors?: unknown; fields?: unknown }).errors ?? (detail as { fields?: unknown }).fields;
    if (e && typeof e === "object" && !Array.isArray(e)) for (const [k, v] of Object.entries(e)) out[k] = String(v);
  }
  return out;
}

// ---------------------------------------------------------------- Text

export function humanize(s: string | null | undefined) {
  if (!s) return "";
  const t = s.replace(/[_.]/g, " ").trim();
  return t.charAt(0).toUpperCase() + t.slice(1);
}

/** "1 incident" / "3 incidents". */
export const plural = (n: number, word: string) => `${n.toLocaleString("en-IN")} ${word}${n === 1 ? "" : "s"}`;

// ---------------------------------------------------------------- review stages (design 2026-12-07)

export type Stage = "new" | "under_review" | "reviewed" | "resolved";
export const STAGES: Stage[] = ["new", "under_review", "reviewed", "resolved"];
const STAGE_LABEL: Record<Stage, string> = { new: "New", under_review: "Under review", reviewed: "Reviewed", resolved: "Resolved" };
const STAGE_TONE: Record<Stage, "red" | "amber" | "blue" | "green"> = { new: "red", under_review: "amber", reviewed: "blue", resolved: "green" };
export const stageLabel = (s: string | null | undefined) => STAGE_LABEL[(s ?? "new") as Stage] ?? humanize(s);
export const stageTone = (s: string | null | undefined) => STAGE_TONE[(s ?? "new") as Stage] ?? "slate";

/** A recorded event is never called cheating: the review outcome, in plain words, or a dash before one exists. */
const OUTCOME_LABEL: Record<string, string> = { false_positive: "No issue", technical_issue: "Technical problem", confirmed: "Confirmed violation" };
export const outcomeLabel = (status: string | null | undefined) => (status && OUTCOME_LABEL[status]) || "—";
