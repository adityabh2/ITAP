import { describe, expect, it } from "vitest";
import { bulkBody, emptySelection, headerState, isSelected, selectAllMatching, selectedCount, syncFilter, togglePage, toggleOne } from "./selection";

const page = [1, 2, 3];

describe("question selection", () => {
  it("selects and clears the current page from the header checkbox", () => {
    let s = togglePage(emptySelection("f1"), page, true);
    expect(headerState(s, page)).toBe("all");
    expect(selectedCount(s, 300)).toBe(3);
    s = togglePage(s, page, false);
    expect(headerState(s, page)).toBe("none");
  });
  it("shows a partial header when some rows are picked, and keeps picks across pages", () => {
    let s = toggleOne(emptySelection("f1"), 2);
    expect(headerState(s, page)).toBe("some");
    s = togglePage(s, [4, 5], true);
    expect(selectedCount(s, 300)).toBe(3);
    expect(headerState(s, page)).toBe("some");
  });
  it("selects all matching questions across pages and sends the filter with the expected total", () => {
    const s = selectAllMatching(togglePage(emptySelection("f1"), page, true));
    expect(selectedCount(s, 312)).toBe(312);
    expect(headerState(s, [9, 10])).toBe("all");
    expect(bulkBody(s, { difficulty: "hard", q: "" }, 312)).toEqual({ filter: { difficulty: "hard" }, expected_total: 312 });
  });
  it("sends ids for a hand-picked selection", () => {
    const s = toggleOne(toggleOne(emptySelection("f1"), 7), 9);
    // Picked ids travel with the filter they were picked under, so the server can skip rows that left the list.
    expect(bulkBody(s, { difficulty: "hard", q: "" }, 312)).toEqual({ ids: [7, 9], filter: { difficulty: "hard" } });
  });
  it("unticking rows while all matching are selected leaves out only those rows", () => {
    let s = toggleOne(selectAllMatching(emptySelection("f1")), 2);
    expect(isSelected(s, 2)).toBe(false);
    expect(isSelected(s, 99)).toBe(true);
    expect(selectedCount(s, 312)).toBe(311);
    expect(headerState(s, page)).toBe("some");
    expect(bulkBody(s, {}, 312)).toEqual({ filter: {}, expected_total: 312, exclude_ids: [2] });
    s = togglePage(s, page, false);
    expect(selectedCount(s, 312)).toBe(309);
    s = togglePage(s, page, true);
    expect(headerState(s, page)).toBe("all");
    expect(bulkBody(s, {}, 312)).toEqual({ filter: {}, expected_total: 312 });
  });
  it("clears the selection when the filters change, never keeping rows outside them", () => {
    const s = selectAllMatching(toggleOne(emptySelection("f1"), 1));
    expect(syncFilter(s, "f1")).toBe(s);
    const next = syncFilter(s, "f2");
    expect(selectedCount(next, 50)).toBe(0);
    expect(next.all).toBe(false);
  });
});
