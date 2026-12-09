import { describe, expect, it } from "vitest";
import { isReviewableIncident, reviewableIncidents } from "./incidents";

describe("isReviewableIncident", () => {
  it("drops recovery and informational events that were only logged", () => {
    for (const event_type of ["tab_visible", "window_focus", "fullscreen_enter", "camera_restored", "microphone_restored", "network_lost", "network_restored", "page_reload"]) {
      expect(isReviewableIncident({ event_type, action_taken: "logged" })).toBe(false);
    }
  });
  it("uses severity from the row when the API sends it", () => {
    expect(isReviewableIncident({ event_type: "something_new", severity: "high", action_taken: "logged" })).toBe(true);
    expect(isReviewableIncident({ event_type: "something_new", severity: "low", action_taken: "logged" })).toBe(false);
    expect(isReviewableIncident({ event_type: "tab_switch", severity: "info", action_taken: "logged" })).toBe(false);
  });
  it("keeps medium/high events and anything with a real action", () => {
    expect(isReviewableIncident({ event_type: "tab_switch", action_taken: "warn" })).toBe(true);
    expect(isReviewableIncident({ event_type: "multiple_faces", action_taken: "logged" })).toBe(true);
    expect(isReviewableIncident({ event_type: "window_blur", action_taken: "final_warn" })).toBe(true);
    expect(isReviewableIncident({ event_type: "window_blur", action_taken: "logged" })).toBe(false);
  });
  it("does not count a device loss restored within the grace period", () => {
    expect(isReviewableIncident({ event_type: "camera_lost", action_taken: "within_grace" })).toBe(false);
    expect(isReviewableIncident({ event_type: "camera_lost", action_taken: "final_warn" })).toBe(true);
  });
  it("filters a list and keeps order", () => {
    const rows = [{ id: 1, event_type: "tab_visible", action_taken: "logged" }, { id: 2, event_type: "camera_lost", action_taken: "warn" }, { id: 3, event_type: "page_reload", action_taken: "logged" }];
    expect(reviewableIncidents(rows).map((r) => r.id)).toEqual([2]);
    expect(reviewableIncidents(undefined)).toEqual([]);
  });
});
