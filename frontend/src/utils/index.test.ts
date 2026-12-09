import { describe, expect, it } from "vitest";
import { fmtDuration, localInputToIso, setOrgTimezone } from "@/utils";

describe("fmtDuration", () => {
  it("formats minutes and seconds", () => {
    expect(fmtDuration(15 * 60_000)).toBe("15:00");
    expect(fmtDuration(59_999)).toBe("00:59");
  });
  it("includes hours when needed", () => {
    expect(fmtDuration(3_600_000 + 61_000)).toBe("1:01:01");
  });
  it("never shows negative time", () => {
    expect(fmtDuration(-5000)).toBe("00:00");
  });
});

describe("localInputToIso", () => {
  it("interprets wall-clock input in the organization time zone", () => {
    setOrgTimezone("Asia/Kolkata");
    expect(localInputToIso("2026-12-07T18:00")).toBe("2026-12-07T12:30:00.000Z");
  });
  it("handles zones with daylight saving", () => {
    setOrgTimezone("Europe/London");
    expect(localInputToIso("2026-07-01T09:00")).toBe("2026-07-01T08:00:00.000Z");
    expect(localInputToIso("2026-12-01T09:00")).toBe("2026-12-01T09:00:00.000Z");
    setOrgTimezone("Asia/Kolkata");
  });
});
