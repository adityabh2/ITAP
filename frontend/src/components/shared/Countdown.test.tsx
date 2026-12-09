import { describe, expect, it } from "vitest";
import { formatCountdown } from "./Countdown";

const s = 1000, m = 60 * s, h = 60 * m, d = 24 * h;

describe("formatCountdown", () => {
  it("uses words for long waits, never a huge clock", () => {
    expect(formatCountdown(20 * d + 5 * h)).toBe("20 days");
    expect(formatCountdown(496 * h)).toBe("20 days");
    expect(formatCountdown(d + 3 * h)).toBe("1 day 3 hours");
    expect(formatCountdown(3 * h + 10 * m)).toBe("3 hours");
    expect(formatCountdown(h + 5 * m)).toBe("1 hour 5 minutes");
    expect(formatCountdown(45 * m + 30 * s)).toBe("45 minutes");
  });
  it("switches to m:ss under ten minutes", () => {
    expect(formatCountdown(9 * m + 5 * s)).toBe("9:05");
    expect(formatCountdown(30 * s)).toBe("0:30");
    expect(formatCountdown(-5)).toBe("0:00");
    expect(formatCountdown(30 * s, { seconds: "words" })).toBe("30 seconds");
  });
});
