import { describe, expect, it } from "vitest";
import { applyTabSwitchRule, tabSwitchRuleOf } from "@/components/shared/assessment";

describe("tab-switch rule", () => {
  const base = { auto_submit: false, policy: { tab_switch: ["warn", "final_warn", "submit"], window_blur: ["warn"] } };

  it("ending immediately = first switch submits, with auto-submit on", () => {
    const s = applyTabSwitchRule(base, "end_now");
    expect(s.policy.tab_switch).toEqual(["submit"]);
    expect(s.auto_submit).toBe(true);
    expect(s.policy.window_blur).toEqual(["warn"]); // other policies untouched
    expect(tabSwitchRuleOf(s)).toBe("end_now");
  });

  it("warn twice then end = submit on the third switch", () => {
    const s = applyTabSwitchRule(base, "end_third");
    expect(s.policy.tab_switch).toEqual(["warn", "final_warn", "submit"]);
    expect(s.auto_submit).toBe(true);
    expect(tabSwitchRuleOf(s)).toBe("end_third");
  });

  it("warn only never ends the exam", () => {
    const s = applyTabSwitchRule({ ...base, auto_submit: true }, "warn_only");
    expect(s.auto_submit).toBe(false);
    expect(tabSwitchRuleOf(s)).toBe("warn_only");
  });

  it("recognises a hand-edited policy as custom", () => {
    expect(tabSwitchRuleOf({ auto_submit: true, policy: { tab_switch: ["warn", "submit"] } })).toBe("custom");
  });
});
