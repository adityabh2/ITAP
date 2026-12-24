import { describe, expect, it } from "vitest";
import { returnPath } from "./returnPath";

describe("returnPath", () => {
  it("keeps a page of the application", () => {
    expect(returnPath("/my/results/4?tab=skills")).toBe("/my/results/4?tab=skills");
  });
  it.each(["//evil.example", "/\\evil.example", "/a\\b", "/\t/evil.example", "https://evil.example", "javascript:alert(1)", "", undefined, null, 5])(
    "sends %j to the start page", (from) => { expect(returnPath(from)).toBe("/"); });
});
