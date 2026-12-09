import { describe, expect, it } from "vitest";
import {
  buildQuery, defaultRange, outcomeLabel, STAGES, stageLabel, stageTone, forceSubmitReasonError, integrityMeta, resolveError, riskBand, serverFieldErrors, severityMeta, validatePolicy, withMode,
} from "./helpers";
import type { IntegrityPolicy } from "./types";

const base: IntegrityPolicy = {
  mode: "proctored", require_camera: true, require_microphone: true, require_fullscreen: true,
  tab_switch: { warn_after: 1, final_warn_after: 3, submit_after: 5 },
  focus_loss: { warn_after: 2, final_warn_after: 4, submit_after: null },
  grace_seconds: { camera: 30, microphone: 30 },
  camera_interruption: "warn", microphone_interruption: "review",
  snapshots: { enabled: true, on_events: ["tab_switch"], min_interval_seconds: 30 },
  auto_submit: true, manual_review_required: false, risk_review_threshold: 70,
};

describe("validatePolicy", () => {
  it("accepts a valid policy", () => expect(validatePolicy(base)).toEqual({}));
  it("requires final warning >= warning and submit >= final warning", () => {
    const e = validatePolicy({ ...base, tab_switch: { warn_after: 3, final_warn_after: 2, submit_after: 1 } });
    expect(e["tab_switch.final_warn_after"]).toBeTruthy();
    const e2 = validatePolicy({ ...base, tab_switch: { warn_after: 1, final_warn_after: 4, submit_after: 2 } });
    expect(e2["tab_switch.submit_after"]).toBeTruthy();
  });
  it("rejects warn_after below 1 and non-integers", () => {
    expect(validatePolicy({ ...base, focus_loss: { warn_after: 0, final_warn_after: 1, submit_after: null } })["focus_loss.warn_after"]).toBeTruthy();
    expect(validatePolicy({ ...base, focus_loss: { warn_after: 1.5, final_warn_after: 2, submit_after: null } })["focus_loss.warn_after"]).toBeTruthy();
  });
  it("checks grace, interval and threshold ranges", () => {
    const e = validatePolicy({ ...base, grace_seconds: { camera: 4, microphone: 301 }, snapshots: { ...base.snapshots, min_interval_seconds: 601 }, risk_review_threshold: 0 });
    expect(Object.keys(e).sort()).toEqual(["grace_seconds.camera", "grace_seconds.microphone", "risk_review_threshold", "snapshots.min_interval_seconds"]);
  });
  it("needs at least one snapshot event when snapshots are on", () => {
    expect(validatePolicy({ ...base, snapshots: { ...base.snapshots, on_events: [] } })["snapshots.on_events"]).toBeTruthy();
    expect(validatePolicy({ ...base, snapshots: { enabled: false, on_events: [], min_interval_seconds: 1 } })).toEqual({});
  });
  it("forbids device requirements in normal mode; withMode clears them", () => {
    expect(validatePolicy({ ...base, mode: "normal" }).require_camera).toBeTruthy();
    const n = withMode(base, "normal");
    expect(n.require_camera || n.require_microphone).toBe(false);
    expect(validatePolicy(n)).toEqual({});
  });
});

describe("decisions", () => {
  it("requires a note to confirm or escalate", () => {
    expect(resolveError("confirmed", " ")).toBeTruthy();
    expect(resolveError("escalated", "")).toBeTruthy();
    expect(resolveError("false_positive", "")).toBeNull();
    expect(resolveError("", "x")).toBeTruthy();
  });
  it("force-submit reason must be 5–500 characters", () => {
    expect(forceSubmitReasonError("abcd")).toBeTruthy();
    expect(forceSubmitReasonError("Medical emergency")).toBeNull();
    expect(forceSubmitReasonError("x".repeat(501))).toBeTruthy();
  });
});

describe("presentation", () => {
  it("maps severity colours and falls back for unknown values", () => {
    expect(severityMeta("high").cls).toContain("rose");
    expect(severityMeta("medium").cls).toContain("amber");
    expect(severityMeta("low").cls).toContain("sky");
    expect(severityMeta("nope").cls).toContain("slate");
    expect(integrityMeta("needs_review").label).toBe("Needs review");
    expect(integrityMeta("weird_state").label).toBe("Weird state");
  });
  it("bands risk against the threshold", () => {
    expect(riskBand(80, 70)).toBe("high");
    expect(riskBand(40, 70)).toBe("medium");
    expect(riskBand(10, 70)).toBe("low");
    expect(riskBand(null)).toBe("low");
  });
});

describe("queries", () => {
  it("keeps wanted keys, drops empties and widens dates to whole days", () => {
    const q = buildQuery({ severity: "high", status: "", other: "x", start: "2026-12-01", end: "2026-12-02", page: 2, page_size: 25 }, ["severity", "status", "start", "end"], { paged: true });
    expect(q.severity).toBe("high");
    expect("status" in q).toBe(false);
    expect("other" in q).toBe(false);
    expect(q.page).toBe(2);
    expect(new Date(String(q.end)).getTime() - new Date(String(q.start)).getTime()).toBe(2 * 86_400_000 - 1);
  });
  it("default range covers N days including today", () => {
    expect(defaultRange(30, new Date(2026, 11, 4))).toEqual({ start: "2026-11-05", end: "2026-12-04" });
  });
  it("reads FastAPI 422 details into field errors", () => {
    expect(serverFieldErrors([{ loc: ["body", "tab_switch", "warn_after"], msg: "bad" }])).toEqual({ "tab_switch.warn_after": "bad" });
    expect(serverFieldErrors({ errors: { risk_review_threshold: "too high" } })).toEqual({ risk_review_threshold: "too high" });
  });
});

describe("review stages", () => {
  it("labels every stage in plain words", () => {
    expect(STAGES.map(stageLabel)).toEqual(["New", "Under review", "Reviewed", "Resolved"]);
    expect(stageLabel(undefined)).toBe("New");
  });
  it("gives each stage its own tone", () => {
    expect(STAGES.map(stageTone)).toEqual(["red", "amber", "blue", "green"]);
  });
  it("never calls an outcome cheating", () => {
    for (const o of ["false_positive", "technical_issue", "confirmed", "escalated", "pending", null]) expect(outcomeLabel(o).toLowerCase()).not.toContain("cheat");
    expect(outcomeLabel("confirmed")).toBe("Confirmed violation");
    expect(outcomeLabel("false_positive")).toBe("No issue");
    expect(outcomeLabel("technical_issue")).toBe("Technical problem");
    expect(outcomeLabel("pending")).toBe("—");
    expect(outcomeLabel(null)).toBe("—");
  });
});
