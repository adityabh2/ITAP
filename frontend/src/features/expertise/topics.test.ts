import { describe, expect, it } from "vitest";
import { hasTopic, sameTopics, tidyTopic, toggleTopic, topicProblem } from "./topics";

describe("topic lists", () => {
  it("treats case and spacing differences as the same topic", () => {
    expect(tidyTopic("  Power   BI ")).toBe("Power BI");
    expect(hasTopic(["AWS", "Linux"], " aws ")).toBe(true);
    expect(hasTopic(["AWS"], "Azure")).toBe(false);
  });
  it("adds a topic, removes it when chosen again, and ignores empty text", () => {
    expect(toggleTopic(["AWS"], "Linux")).toEqual(["AWS", "Linux"]);
    expect(toggleTopic(["AWS", "Linux"], "aws")).toEqual(["Linux"]);
    expect(toggleTopic(["AWS"], "   ")).toEqual(["AWS"]);
  });
  it("explains why a topic cannot be added", () => {
    expect(topicProblem([], "x".repeat(61))).toMatch(/60 characters/);
    const full = Array.from({ length: 50 }, (_, i) => `T${i}`);
    expect(topicProblem(full, "One more")).toMatch(/up to 50/);
    expect(topicProblem(full, "t3")).toBeNull();
    expect(topicProblem(["AWS"], "Linux")).toBeNull();
  });
  it("knows when nothing changed, whatever the order", () => {
    expect(sameTopics(["AWS", "Linux"], ["linux", "AWS"])).toBe(true);
    expect(sameTopics(["AWS"], ["AWS", "Linux"])).toBe(false);
  });
});
