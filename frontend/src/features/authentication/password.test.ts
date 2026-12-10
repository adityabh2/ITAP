import { describe, expect, it } from "vitest";
import { passwordProblem, passwordStrength } from "./password";

describe("passwordProblem", () => {
  it("accepts a long password with an uppercase letter and a digit", () => {
    expect(passwordProblem("An0therStrongOne")).toBeNull();
  });
  it("refuses short, all-lowercase or digit-free passwords", () => {
    expect(passwordProblem("Sh0rt")).not.toBeNull();
    expect(passwordProblem("alllowercase123")).not.toBeNull();
    expect(passwordProblem("NoDigitsInHereAtAll")).not.toBeNull();
  });
  it("refuses the current password again", () => {
    expect(passwordProblem("An0therStrongOne", "An0therStrongOne")).toBe("The new password must be different");
    expect(passwordProblem("An0therStrongOne", "Str0ngPassw0rd")).toBeNull();
  });
});

describe("passwordStrength", () => {
  it("counts the rules met, from 0 to 4", () => {
    expect(passwordStrength("")).toBe(0);
    expect(passwordStrength("abc")).toBe(0);
    expect(passwordStrength("Abcdefghij")).toBe(2);
    expect(passwordStrength("An0therStrongOne")).toBe(4);
  });
});

import { generateTempPassword } from "./password";

describe("generateTempPassword", () => {
  it("always satisfies the password rule and differs between calls", () => {
    const made = Array.from({ length: 200 }, generateTempPassword);
    for (const p of made) {
      expect(passwordProblem(p)).toBeNull();
      expect(p).toHaveLength(14);
      expect(p).not.toMatch(/[0O1lI]/);
    }
    expect(new Set(made).size).toBe(200);
  });
});
