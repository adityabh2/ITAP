// @vitest-environment jsdom
import { beforeEach, describe, expect, it } from "vitest";
import { migrateStorage } from "./api-client";

describe("browser settings saved under the old product names", () => {
  beforeEach(() => localStorage.clear());
  it("move to the TALVO names once and the old entries are removed", () => {
    localStorage.setItem("skillorbit.token", "t1");
    localStorage.setItem("merit.examStudio.draft.v1", "{}");
    migrateStorage([localStorage]);
    expect(localStorage.getItem("itap.token")).toBe("t1");
    expect(localStorage.getItem("itap.examStudio.draft.v1")).toBe("{}");
    expect(localStorage.getItem("skillorbit.token")).toBeNull();
  });
  it("never overwrite a newer TALVO value", () => {
    localStorage.setItem("skillorbit.theme", "dark");
    localStorage.setItem("itap.theme", "light");
    migrateStorage([localStorage]);
    expect(localStorage.getItem("itap.theme")).toBe("light");
    expect(localStorage.getItem("skillorbit.theme")).toBeNull();
  });
});
