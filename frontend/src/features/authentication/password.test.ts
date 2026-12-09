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
