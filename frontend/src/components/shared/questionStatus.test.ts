import { describe, expect, it } from "vitest";
import { QUESTION_STATUSES, questionStatusLabel } from "./assessment";

describe("question status labels (TALVO wording)", () => {
  it("shows the brief's names for stored statuses", () => {
    expect(questionStatusLabel("active")).toBe("Approved");
    expect(questionStatusLabel("draft")).toBe("Pending review");
    expect(questionStatusLabel("rejected")).toBe("Rejected");
    expect(questionStatusLabel("archived")).toBe("Archived");
    expect(questionStatusLabel("blocked")).toBe("Deactivated");
    expect(questionStatusLabel("superseded")).toBe("Older version");
  });
  it("falls back to a readable label for unknown values", () => {
    expect(questionStatusLabel("something_new")).toBe("Something new");
    expect(questionStatusLabel(null)).toBe("—");
  });
  it("offers every stored status as a filter, approved first", () => {
    expect(QUESTION_STATUSES.map((s) => s.value)).toEqual(["active", "draft", "rejected", "blocked", "archived", "superseded"]);
  });
});
