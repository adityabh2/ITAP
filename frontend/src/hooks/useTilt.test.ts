import { describe, expect, it } from "vitest";
import { tiltAt } from "./useTilt";

describe("tiltAt", () => {
  it("is flat in the middle, turns towards the pointer and never past the limit", () => {
    expect(tiltAt(50, 50, 100, 100, 8)).toEqual({ rx: 0, ry: 0 });
    expect(tiltAt(100, 0, 100, 100, 8)).toEqual({ rx: 8, ry: 8 });
    expect(tiltAt(900, 900, 100, 100, 8)).toEqual({ rx: -8, ry: 8 });
    expect(tiltAt(5, 5, 0, 0, 8)).toEqual({ rx: 0, ry: 0 });
  });
});
